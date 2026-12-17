import 'package:record/record.dart';

import '../conexao/protocolo.dart';

/// Configurações de captura do microfone em comparação (2026-12-17). A atual
/// é a [a]; as outras ficam no seletor "Captura (teste)" da configuração
/// (toque longo) até a medição escolher uma. O código vai no `hello`
/// (`captura`) e o servidor o grava no registro de cada turno.
enum PerfilCaptura {
  /// VOICE_RECOGNITION com cancelamento de eco (a de sempre).
  a(
    'A',
    'Reconhecimento de voz + cancelamento de eco (atual)',
    AndroidAudioSource.voiceRecognition,
    eco: true,
  ),

  /// VOICE_RECOGNITION sem nenhum efeito.
  b(
    'B',
    'Reconhecimento de voz, sem efeitos',
    AndroidAudioSource.voiceRecognition,
  ),

  /// VOICE_RECOGNITION com cancelamento de eco, supressão de ruído e ganho
  /// automático.
  d(
    'D',
    'Reconhecimento de voz + eco, ruído e ganho',
    AndroidAudioSource.voiceRecognition,
    eco: true,
    ruido: true,
    ganho: true,
  ),

  /// VOICE_COMMUNICATION: o processamento de chamada do próprio Android.
  e(
    'E',
    'Comunicação (processamento do Android)',
    AndroidAudioSource.voiceCommunication,
  );

  const PerfilCaptura(
    this.codigo,
    this.descricao,
    this.fonte, {
    this.eco = false,
    this.ruido = false,
    this.ganho = false,
  });

  final String codigo;
  final String descricao;
  final AndroidAudioSource fonte;
  final bool eco;
  final bool ruido;
  final bool ganho;

  static const padrao = PerfilCaptura.a;

  /// O perfil pelo código salvo; desconhecido, o [padrao].
  static PerfilCaptura doCodigo(String? codigo) => PerfilCaptura.values
      .firstWhere((p) => p.codigo == codigo, orElse: () => padrao);

  /// A configuração do gravador: PCM 16 kHz mono, no [dispositivo] (o
  /// microfone USB, se houver) ou no padrão do Android.
  RecordConfig configuracao([InputDevice? dispositivo]) => RecordConfig(
    encoder: AudioEncoder.pcm16bits,
    sampleRate: taxaEntrada,
    numChannels: 1,
    device: dispositivo,
    echoCancel: eco,
    noiseSuppress: ruido,
    autoGain: ganho,
    androidConfig: AndroidRecordConfig(audioSource: fonte),
  );
}

/// O microfone externo USB-C, se houver um entre as [entradas]; senão `null`
/// (vale o microfone padrão do Android).
InputDevice? microfoneUsb(Iterable<InputDevice> entradas) {
  for (final d in entradas) {
    if (d.type == InputDeviceType.usb) return d;
  }
  return null;
}
