import 'dart:async';
import 'dart:typed_data';

import 'package:record/record.dart';

import '../conexao/protocolo.dart';

/// Capta o microfone em PCM 16 kHz mono e entrega blocos de 20 ms (640 bytes).
class Captura {
  final _gravador = AudioRecorder();
  StreamSubscription<Uint8List>? _assinatura;
  final _sobra = BytesBuilder(copy: false);

  bool _querAtiva = false;

  /// Abrir e fechar o gravador ficam em fila: no modo contínuo o microfone
  /// fecha e reabre a cada fala do robô, e duas aberturas ao mesmo tempo
  /// deixariam o gravador duplicado.
  Future<void> _ultima = Future.value();

  /// Verdadeiro do pedido de [iniciar] até [parar].
  bool get ativa => _querAtiva;

  /// Pede a permissão do microfone, se ainda não foi dada.
  Future<bool> pedirPermissao() => _gravador.hasPermission();

  /// Começa a captar. [aoBloco] recebe cada bloco de 20 ms.
  Future<bool> iniciar(void Function(Uint8List bloco) aoBloco) {
    _querAtiva = true;
    return _emOrdem(() => _abrir(aoBloco));
  }

  /// Para de captar e descarta o pedaço de bloco que sobrou.
  Future<void> parar() {
    _querAtiva = false;
    return _emOrdem(_fechar);
  }

  Future<T> _emOrdem<T>(Future<T> Function() operacao) {
    final resultado = _ultima.then((_) => operacao());
    _ultima = resultado.then((_) {}, onError: (_) {});
    return resultado;
  }

  Future<bool> _abrir(void Function(Uint8List bloco) aoBloco) async {
    if (!_querAtiva) return false; // parar() veio antes de abrir
    if (_assinatura != null) return true;
    if (!await _gravador.hasPermission()) {
      _querAtiva = false;
      return false;
    }
    _sobra.clear();
    final fluxo = await _gravador.startStream(
      const RecordConfig(
        encoder: AudioEncoder.pcm16bits,
        sampleRate: taxaEntrada,
        numChannels: 1,
        // Tira do microfone a voz do próprio robô: o microfone fica aberto
        // enquanto ele fala, para perceber quando a pessoa o interrompe.
        echoCancel: true,
        androidConfig: AndroidRecordConfig(
          audioSource: AndroidAudioSource.voiceRecognition,
        ),
      ),
    );
    _assinatura = fluxo.listen((dados) {
      _sobra.add(dados);
      if (_sobra.length < bytesPorBloco) return;
      final tudo = _sobra.takeBytes();
      final inteiros = tudo.length ~/ bytesPorBloco * bytesPorBloco;
      for (var i = 0; i < inteiros; i += bytesPorBloco) {
        aoBloco(Uint8List.sublistView(tudo, i, i + bytesPorBloco));
      }
      if (inteiros < tudo.length) {
        _sobra.add(Uint8List.sublistView(tudo, inteiros));
      }
    });
    return true;
  }

  Future<void> _fechar() async {
    final assinatura = _assinatura;
    if (assinatura == null) return;
    _assinatura = null;
    await assinatura.cancel();
    await _gravador.stop();
    _sobra.clear();
  }

  Future<void> liberar() async {
    await parar();
    await _gravador.dispose();
  }
}
