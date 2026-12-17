import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:wakelock_plus/wakelock_plus.dart';

import 'audio/captura.dart';
import 'audio/gravacao.dart';
import 'audio/interrupcao.dart';
import 'audio/reproducao.dart';
import 'camera/olhos.dart';
import 'config/config.dart';
import 'conexao/cliente.dart';
import 'conexao/protocolo.dart';
import 'rosto/estado_rosto.dart';

/// Junta conexão, microfone e alto-falante e decide o estado do rosto.
///
/// Dois modos de ativação, conforme o `hello` do servidor:
///
/// - `toque`: um toque inicia a escuta; o servidor decide o fim da fala pelo
///   VAD e manda `pensando` (ou `ocioso`, se ninguém falou). O microfone só
///   fica ligado durante a escuta.
/// - `palavra`: o microfone fica aberto o tempo todo e o servidor espera o
///   nome "Pegasus". O toque continua valendo.
///
/// Enquanto o robô fala, o áudio do microfone não vai ao servidor (seria o
/// eco da voz dele). No modo `palavra` o microfone segue aberto, com o
/// cancelamento de eco do Android, e [DetectorInterrupcao] percebe quando a
/// pessoa fala por cima: o robô se cala e passa a ouvir. No modo `toque` o
/// microfone fica fechado. Tocar enquanto o robô pensa ou fala envia `abort`
/// e volta a ouvir.
class Robo {
  Robo(this._config, {GravacaoTeste? gravacao})
    : _cliente = Cliente(_config),
      gravacao = gravacao ?? GravacaoTeste() {
    _captura.perfil = _config.captura;
  }

  /// Modo de gravação de teste (toque longo, com consentimento).
  final GravacaoTeste gravacao;

  Config _config;
  final Cliente _cliente;
  final _captura = Captura();
  final _reproducao = Reproducao();
  final _olhos = Olhos();
  final _assinaturas = <StreamSubscription<Object>>[];

  EstadoServidor _servidor = EstadoServidor.ocioso;

  /// Pedimos `listen_start` e o servidor ainda não respondeu `ouvindo`.
  /// Enquanto isso, o áudio que chega é resto do turno interrompido e é
  /// descartado, e estados antigos não desligam o microfone.
  bool _aguardandoEscuta = false;

  /// Modo `palavra`: do primeiro `tts_start` até tocar todo o áudio
  /// recebido, mais uma pequena folga para o fim do som sair do alto-falante.
  /// Nesse tempo o microfone só alimenta o detector de interrupção.
  bool _vozDoRobo = false;
  final _detector = DetectorInterrupcao();
  int _blocosCalibracao = 0;
  Timer? _timerReabrir;
  static const _caudaVoz = Duration(milliseconds: 250);

  final estado = ValueNotifier<EstadoRosto>(EstadoRosto.desconectado);

  /// Emoção sobreposta ao estado. Volta a `neutro` num novo `listen_start`
  /// ou depois de [_duracaoEmocao] com o rosto ocioso (fala já tocada).
  final emocao = ValueNotifier<Emocao>(Emocao.neutro);
  Timer? _timerEmocao;
  static const _duracaoEmocao = Duration(seconds: 10);

  /// Modo `palavra`, rosto ocioso e microfone aberto: o robô está ouvindo à
  /// espera do nome. O rosto mostra um sinal discreto.
  final esperandoNome = ValueNotifier<bool>(false);

  /// Modo `palavra`: janela de conversa aberta (`conversation
  /// "conversando"`): a próxima fala vira pergunta sem o nome, e o rosto
  /// fica atento. Ao conectar, e depois de `esperando_nome`, é falso.
  bool _conversando = false;

  /// Aviso para diagnóstico: sem permissão do microfone, motivo da queda da
  /// conexão (como token inválido), servidor de linguagem fora do ar, erro
  /// do servidor ou "Olhando…". Não aparece no rosto (só olhos e boca): fica
  /// na linha de estado do topo da tela de configuração (toque longo).
  final aviso = ValueNotifier<String?>(null);

  Config get config => _config;

  /// O microfone em uso ("interno" ou o USB-C), para a configuração.
  ValueListenable<String> get microfone => _captura.microfone;

  bool get _continuo => _cliente.ativacao == Ativacao.palavra;

  static const _semLinguagem = 'Servidor de linguagem fora do ar';

  /// Volume da voz que está tocando (RMS, 0 a 1), para a boca do rosto.
  double nivelVoz() => _reproducao.nivel();

  Future<void> iniciar() async {
    unawaited(WakelockPlus.enable());
    _cliente.conectado.addListener(_aoMudarConexao);
    _cliente.motivo.addListener(_atualizar);
    _reproducao.tocando.addListener(_atualizar);
    _assinaturas
      ..add(_cliente.mensagens.listen(_aoMensagem))
      ..add(_cliente.audio.listen(_aoAudio));
    _cliente.temCamera = await _olhos.procurar();
    _cliente.iniciar();
    await _captura.pedirPermissao();
  }

  Future<void> trocarConfig(Config config) async {
    _config = config;
    // A nova configuração de captura vale na reabertura do microfone, que
    // acontece na reconexão abaixo.
    _captura.perfil = config.captura;
    await config.salvar();
    _cliente.trocarConfig(config);
  }

  /// Toque na tela: inicia a escuta. Se o robô estiver pensando ou falando,
  /// envia `abort` e começa a ouvir. Durante a escuta, um toque encerra a
  /// fala antes do VAD (`listen_stop`).
  Future<void> aoTocar() async {
    if (!_cliente.conectado.value) {
      _cliente.trocarConfig(_config); // tenta de novo agora
      return;
    }
    // Servidor de linguagem fora do ar: o servidor não escuta.
    if (_servidor == EstadoServidor.desconectado) return;
    if (_escutando) {
      // No modo contínuo o microfone segue aberto depois do listen_stop.
      if (!_continuo) await _pararMicrofone();
      _cliente.enviarTexto(listenStop());
      return;
    }
    final ocupado =
        _servidor == EstadoServidor.pensando ||
        _servidor == EstadoServidor.falando ||
        _reproducao.tocando.value;
    _reproducao.descartar();
    // O `ocioso` que responde ao abort chega antes do `ouvindo` e é
    // ignorado porque já estamos aguardando a escuta.
    if (ocupado) _cliente.enviarTexto(abort());
    _aguardandoEscuta = true;
    aviso.value = null;
    _timerEmocao?.cancel();
    emocao.value = Emocao.neutro;
    _timerReabrir?.cancel();
    _vozDoRobo = false;
    _cliente.enviarTexto(listenStart());
    gravacao.novaFala();
    final ok = await _captura.iniciar(_aoMicrofone);
    if (!ok) {
      _cliente.enviarTexto(abort());
      aviso.value = 'Sem permissão para usar o microfone';
    }
    _atualizar();
  }

  Future<void> liberar() async {
    gravacao.desativar();
    _timerEmocao?.cancel();
    _timerReabrir?.cancel();
    for (final a in _assinaturas) {
      await a.cancel();
    }
    await _cliente.parar();
    await _captura.liberar();
    await _reproducao.liberar();
    unawaited(WakelockPlus.disable());
  }

  Future<void> _aoMudarConexao() async {
    if (_cliente.conectado.value) {
      aviso.value = null;
      await _reproducao.preparar(_cliente.taxaSaida);
      if (_continuo) await _abrirMicrofone();
    } else {
      _servidor = EstadoServidor.ocioso;
      _aguardandoEscuta = false;
      _vozDoRobo = false;
      _conversando = false;
      _timerReabrir?.cancel();
      _reproducao.descartar();
      await _captura.parar();
    }
    _atualizar();
  }

  void _aoMensagem(MensagemServidor msg) {
    switch (msg) {
      case Estado(:final estado):
        _servidor = estado;
        if (estado == EstadoServidor.ouvindo) {
          _aguardandoEscuta = false;
        } else if (estado == EstadoServidor.desconectado) {
          // O turno foi interrompido e o robô não escuta até o vLLM voltar.
          // No modo palavra o microfone segue aberto (o servidor descarta o
          // áudio) para voltar a ouvir assim que chegar o `ocioso`.
          _aguardandoEscuta = false;
          _reproducao.descartar();
          if (!_continuo && _captura.ativa) unawaited(_pararMicrofone());
          aviso.value = _semLinguagem;
        } else if (!_continuo && !_aguardandoEscuta && _captura.ativa) {
          // O servidor saiu da escuta (pensando, ou ocioso após abort).
          unawaited(_pararMicrofone());
        }
        if (estado != EstadoServidor.desconectado &&
            aviso.value == _semLinguagem) {
          aviso.value = null;
        }
      case Stt(:final texto):
        // A fala reconhecida não é desenhada nem guardada como aviso; com a
        // gravação de teste ligada, vai junto com o WAV, só no tablet.
        unawaited(
          gravacao.cortar(
            texto,
            captura: _config.captura.codigo,
            microfone: _captura.microfone.value,
          ),
        );
      case TtsStart(:final taxa):
        // Resto do turno interrompido: o áudio dele será descartado.
        if (_aguardandoEscuta) break;
        if (taxa != null) unawaited(_reproducao.preparar(taxa));
        if (_continuo && !_vozDoRobo) {
          // Antes do primeiro som, o microfone deixa de ir ao servidor (o
          // robô não ouve a própria voz, que também diz "Pegasus") e passa
          // a só vigiar se a pessoa fala por cima.
          _vozDoRobo = true;
          _detector.limpar();
          _timerReabrir?.cancel();
        }
      case Erro(:final mensagem):
        aviso.value = mensagem;
      case MudaEmocao(emocao: final e):
        emocao.value = e;
      case Conversa(estado: final c, :final prazo):
        // Fim da conversa (despedida ou silêncio): a gravação de teste desliga.
        if (_conversando && c == EstadoConversa.esperandoNome) {
          gravacao.desativar();
        }
        _conversando = c == EstadoConversa.conversando;
        debugPrint(
          '[Robo] conversa: ${c.name}'
          '${prazo == null ? '' : ' (${prazo.inMilliseconds} ms)'}',
        );
      case PedidoCamera():
        unawaited(_fotografar(msg));
      case HelloServidor() || TtsEnd() || Pong():
        break;
    }
    _atualizar();
  }

  void _aoAudio(Uint8List pcm) {
    if (_aguardandoEscuta) return;
    // No modo toque, microfone ligado quer dizer que o usuário interrompeu.
    if (!_continuo && _captura.ativa) return;
    _reproducao.tocar(pcm);
  }

  /// O que o rosto mostra como escuta. No modo `palavra`, `ouvindo` do
  /// servidor já vale assim que a voz do robô acaba de tocar, sem esperar o
  /// microfone reabrir (senão o rosto piscaria em `pensando`).
  bool get _escutaNaTela => _continuo
      ? (_aguardandoEscuta || _servidor == EstadoServidor.ouvindo) &&
            !_reproducao.tocando.value
      : _captura.ativa;

  /// O usuário está falando para o robô (não só o microfone aberto à espera
  /// do nome).
  bool get _escutando => _continuo
      ? !_vozDoRobo &&
            (_aguardandoEscuta || _servidor == EstadoServidor.ouvindo)
      : _captura.ativa;

  Future<void> _abrirMicrofone() async {
    final ok = await _captura.iniciar(_aoMicrofone);
    if (!ok && _cliente.conectado.value) {
      aviso.value = 'Sem permissão para usar o microfone';
    }
    _atualizar();
  }

  Future<void> _pararMicrofone() async {
    await _captura.parar();
    _atualizar();
  }

  /// Modo `palavra`: reabre o microfone quando a voz do robô terminou de
  /// tocar e o servidor já saiu da fala (`ocioso` ou `ouvindo`).
  void _talvezReabrir() {
    final pode =
        _continuo &&
        _vozDoRobo &&
        _cliente.conectado.value &&
        !_reproducao.tocando.value &&
        (_servidor == EstadoServidor.ocioso ||
            _servidor == EstadoServidor.ouvindo);
    if (!pode) {
      _timerReabrir?.cancel();
      _timerReabrir = null;
      return;
    }
    _timerReabrir ??= Timer(_caudaVoz, () {
      _timerReabrir = null;
      _vozDoRobo = false;
      _detector.limpar();
      unawaited(_abrirMicrofone());
    });
  }

  static const _olhando = 'Olhando…';

  /// Visão sob demanda: a pessoa pediu para o robô olhar. A câmera liga só
  /// agora, tira as fotos pedidas e desliga; o aviso fica na tela de configuração.
  Future<void> _fotografar(PedidoCamera pedido) async {
    aviso.value = _olhando;
    try {
      final fotos = await _olhos.fotografar(pedido.quadros, pedido.intervalo);
      _cliente.enviarTexto(cameraFrames(pedido.id, fotos));
    } on FalhaCamera catch (e) {
      _cliente.enviarTexto(cameraError(pedido.id, e.motivo));
    } on Object catch (e) {
      debugPrint('[Robo] falha na câmera: $e');
      _cliente.enviarTexto(cameraError(pedido.id, 'falha'));
    } finally {
      if (aviso.value == _olhando) aviso.value = null;
    }
  }

  /// Cada bloco de 20 ms do microfone: vai ao servidor, ou, com a voz do robô
  /// tocando, ao detector de interrupção.
  void _aoMicrofone(Uint8List bloco) {
    if (!_vozDoRobo) {
      _cliente.enviarAudio(bloco);
      gravacao.bloco(bloco);
      return;
    }
    final falou = _detector.processar(bloco, _reproducao.nivel());
    if (++_blocosCalibracao >= 50) {
      // Uma linha por segundo, para calibrar o detector com o tablet real.
      debugPrint(
        '[Interrupcao] pico microfone ${_detector.picoMicrofone.toStringAsFixed(3)}'
        ' · pico robô ${_detector.picoRobo.toStringAsFixed(3)}',
      );
      _blocosCalibracao = 0;
      _detector.picoMicrofone = _detector.picoRobo = 0;
    }
    if (falou) _interromper();
  }

  /// A pessoa falou por cima do robô: corta a voz e abre a escuta. O
  /// `listen_start` interrompe o turno no servidor; o começo da fala, ouvido
  /// antes da decisão, vai logo depois dele.
  void _interromper() {
    final inicio = _detector.tomarRecentes();
    debugPrint('[Robo] interrompido pela fala do usuário');
    _reproducao.descartar();
    _timerReabrir?.cancel();
    _timerReabrir = null;
    _vozDoRobo = false;
    _aguardandoEscuta = true;
    aviso.value = null;
    _timerEmocao?.cancel();
    emocao.value = Emocao.neutro;
    _cliente.enviarTexto(listenStart());
    gravacao.novaFala();
    for (final bloco in inicio) {
      _cliente.enviarAudio(bloco);
      gravacao.bloco(bloco);
    }
    _atualizar();
  }

  void _atualizar() {
    final anterior = estado.value;
    _talvezReabrir();
    estado.value = estadoExibido(
      conectado: _cliente.conectado.value,
      microfone: _escutaNaTela,
      aguardandoEscuta: _aguardandoEscuta,
      tocando: _reproducao.tocando.value,
      servidor: _servidor,
    );
    esperandoNome.value =
        _continuo &&
        !_conversando &&
        estado.value == EstadoRosto.ocioso &&
        _captura.ativa;
    if (!_cliente.conectado.value && _cliente.motivo.value != null) {
      aviso.value = _cliente.motivo.value;
    }
    // A emoção some um tempo depois de o rosto ficar ocioso, isto é, depois
    // que a fala terminou de tocar (não no `ocioso` do servidor, que chega
    // enquanto o áudio ainda toca).
    if (estado.value != anterior) {
      _timerEmocao?.cancel();
      if (estado.value == EstadoRosto.ocioso) {
        _timerEmocao = Timer(_duracaoEmocao, () {
          emocao.value = Emocao.neutro;
        });
      }
    }
  }
}
