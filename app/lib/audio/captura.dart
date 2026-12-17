import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/foundation.dart';
import 'package:record/record.dart';

import '../conexao/protocolo.dart';
import 'perfil_captura.dart';

/// Capta o microfone em PCM 16 kHz mono e entrega blocos de 20 ms (640 bytes).
class Captura {
  final _gravador = AudioRecorder();
  StreamSubscription<Uint8List>? _assinatura;
  final _sobra = BytesBuilder(copy: false);

  bool _querAtiva = false;

  /// A configuração de captura em uso (fonte e efeitos); vale na próxima
  /// abertura do microfone.
  PerfilCaptura perfil = PerfilCaptura.padrao;

  /// O microfone da última abertura: "interno" ou o nome do USB-C. Aparece
  /// na tela de configuração.
  final microfone = ValueNotifier<String>('interno');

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
    // Microfone externo USB-C: procurado a cada abertura (o microfone reabre
    // a cada fala do robô), assim um ligado ou tirado vale logo.
    final usb = await _procurarUsb();
    microfone.value = usb?.label ?? 'interno';
    final fluxo = await _gravador.startStream(perfil.configuracao(usb));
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

  Future<InputDevice?> _procurarUsb() async {
    try {
      return microfoneUsb(await _gravador.listInputDevices());
    } on Object catch (e) {
      debugPrint('[Captura] não consegui listar os microfones: $e');
      return null;
    }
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
