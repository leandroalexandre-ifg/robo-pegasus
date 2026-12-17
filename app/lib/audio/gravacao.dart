import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/foundation.dart';
import 'package:path_provider/path_provider.dart';

import '../conexao/protocolo.dart';
import 'interrupcao.dart' show rmsPcm16;

/// Modo de gravação de teste: guarda as falas em WAV no próprio tablet, para
/// montar uma bateria com voz humana. Só liga com o consentimento de quem vai
/// falar (diálogo na configuração, a cada ativação), mostra um ponto vermelho
/// no rosto enquanto grava e desliga sozinho depois de [limite], no fim da
/// conversa e ao fechar o app.
///
/// Nada vai ao servidor além do fluxo normal da conversa: os arquivos ficam
/// só na pasta do app no tablet (`…/Android/data/<app>/files/gravacoes`, que
/// o `adb pull` copia e o backup do Android não leva).
///
/// Cada fala é o áudio enviado ao servidor desde o começo da escuta (ou o
/// último corte) até a transcrição (`stt`), sem o silêncio das pontas: um
/// `.wav` (16 kHz, mono, 16 bits) e um `.txt` com a configuração de captura,
/// o microfone e o texto que o Whisper ouviu (rascunho do rótulo).
class GravacaoTeste {
  GravacaoTeste({
    Future<Directory> Function()? pasta,
    this.limite = const Duration(minutes: 30),
    DateTime Function()? agora,
  }) : _pasta = pasta ?? _pastaPadrao,
       _agora = agora ?? DateTime.now;

  final Future<Directory> Function() _pasta;
  final DateTime Function() _agora;
  final Duration limite;

  /// Verdadeiro enquanto grava (o rosto mostra o ponto vermelho).
  final ativa = ValueNotifier<bool>(false);

  /// No máximo 30 s de áudio por fala: o mais antigo sai.
  static const maxBytes = 30 * taxaEntrada * 2;

  final _blocos = <Uint8List>[];
  int _bytes = 0;
  Timer? _timer;
  int _seq = 0;

  static Future<Directory> _pastaPadrao() async {
    final base =
        await getExternalStorageDirectory() ??
        await getApplicationDocumentsDirectory();
    return Directory('${base.path}/gravacoes');
  }

  /// Liga a gravação (o consentimento já foi dado na configuração).
  void ativar() {
    _timer?.cancel();
    _timer = Timer(limite, desativar);
    _limpar();
    ativa.value = true;
    debugPrint('[Gravacao] ligada por ${limite.inMinutes} min');
  }

  void desativar() {
    _timer?.cancel();
    _timer = null;
    _limpar();
    if (ativa.value) debugPrint('[Gravacao] desligada');
    ativa.value = false;
  }

  /// Uma nova fala começa (`listen_start`): o áudio de antes não é dela.
  void novaFala() => _limpar();

  /// Um bloco de áudio que foi ao servidor.
  void bloco(Uint8List bloco) {
    if (!ativa.value) return;
    _blocos.add(Uint8List.fromList(bloco));
    _bytes += bloco.length;
    while (_bytes > maxBytes && _blocos.isNotEmpty) {
      _bytes -= _blocos.removeAt(0).length;
    }
  }

  /// A transcrição chegou: grava a fala ouvida até aqui. Devolve o `.wav`
  /// gravado, ou `null` (desligada, ou só silêncio).
  Future<File?> cortar(
    String ouvido, {
    required String captura,
    required String microfone,
  }) async {
    if (!ativa.value || _blocos.isEmpty) return null;
    final pcm = aparar(_juntar());
    _limpar();
    if (pcm.length < taxaEntrada * 2 * 3 ~/ 10) return null; // menos de 0,3 s
    final pasta = await _pasta();
    await pasta.create(recursive: true);
    final nome =
        '${_carimbo(_agora())}-${(++_seq).toString().padLeft(3, '0')}'
        '-$captura';
    final wav = File('${pasta.path}/fala-$nome.wav');
    await wav.writeAsBytes(montarWav(pcm), flush: true);
    await File('${pasta.path}/fala-$nome.txt').writeAsString(
      'captura=$captura\nmicrofone=$microfone\nouvido=$ouvido\n',
      flush: true,
    );
    debugPrint('[Gravacao] ${wav.path}');
    return wav;
  }

  /// Quantas falas estão gravadas no tablet.
  Future<int> contar() async {
    final pasta = await _pasta();
    if (!await pasta.exists()) return 0;
    return pasta.list().where((f) => f.path.endsWith('.wav')).length;
  }

  /// Apaga todas as gravações do tablet.
  Future<void> apagarTudo() async {
    final pasta = await _pasta();
    if (await pasta.exists()) await pasta.delete(recursive: true);
    debugPrint('[Gravacao] gravações apagadas');
  }

  void _limpar() {
    _blocos.clear();
    _bytes = 0;
  }

  Uint8List _juntar() {
    final tudo = BytesBuilder(copy: false);
    for (final b in _blocos) {
      tudo.add(b);
    }
    return tudo.takeBytes();
  }

  static String _carimbo(DateTime t) {
    String d(int n) => n.toString().padLeft(2, '0');
    return '${t.year}${d(t.month)}${d(t.day)}-${d(t.hour)}${d(t.minute)}'
        '${d(t.second)}';
  }
}

/// O PCM sem o silêncio das pontas: blocos de 20 ms com RMS abaixo de
/// [limiar] no começo e no fim saem, deixando [margem] de cada lado. Só
/// silêncio: vazio.
Uint8List aparar(
  Uint8List pcm, {
  double limiar = 0.01,
  Duration margem = const Duration(milliseconds: 300),
}) {
  final n = pcm.length ~/ bytesPorBloco;
  int? primeiro;
  int? ultimo;
  for (var i = 0; i < n; i++) {
    final bloco = Uint8List.sublistView(
      pcm,
      i * bytesPorBloco,
      (i + 1) * bytesPorBloco,
    );
    if (rmsPcm16(bloco) >= limiar) {
      primeiro ??= i;
      ultimo = i;
    }
  }
  if (primeiro == null || ultimo == null) return Uint8List(0);
  final folga = margem.inMilliseconds ~/ msPorBloco;
  final inicio = (primeiro - folga).clamp(0, n) * bytesPorBloco;
  final fim = ((ultimo + 1 + folga).clamp(0, n)) * bytesPorBloco;
  return Uint8List.sublistView(pcm, inicio, fim);
}

/// Um WAV (RIFF, PCM 16 bits, mono) com o [pcm].
Uint8List montarWav(Uint8List pcm, {int taxa = taxaEntrada}) {
  final cabecalho = ByteData(44);
  void texto(int pos, String s) {
    for (var i = 0; i < s.length; i++) {
      cabecalho.setUint8(pos + i, s.codeUnitAt(i));
    }
  }

  texto(0, 'RIFF');
  cabecalho.setUint32(4, 36 + pcm.length, Endian.little);
  texto(8, 'WAVE');
  texto(12, 'fmt ');
  cabecalho.setUint32(16, 16, Endian.little); // tamanho do bloco fmt
  cabecalho.setUint16(20, 1, Endian.little); // PCM
  cabecalho.setUint16(22, 1, Endian.little); // mono
  cabecalho.setUint32(24, taxa, Endian.little);
  cabecalho.setUint32(28, taxa * 2, Endian.little); // bytes por segundo
  cabecalho.setUint16(32, 2, Endian.little); // bytes por amostra
  cabecalho.setUint16(34, 16, Endian.little); // bits por amostra
  texto(36, 'data');
  cabecalho.setUint32(40, pcm.length, Endian.little);
  return (BytesBuilder(copy: false)
        ..add(cabecalho.buffer.asUint8List())
        ..add(pcm))
      .takeBytes();
}
