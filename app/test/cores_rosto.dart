import 'dart:ui' as ui;

import 'package:robo_pegasus/conexao/protocolo.dart';
import 'package:robo_pegasus/rosto/animador.dart';
import 'package:robo_pegasus/rosto/estado_rosto.dart';
import 'package:robo_pegasus/rosto/pintor_rosto.dart';

/// Desenha o rosto já assentado no [estado] com a [emocao] e devolve as cores
/// (RGB, sem alfa) de todos os pixels pintados. Com [esperandoNome], o
/// sinal de espera do nome também aparece (só no ocioso).
Future<Set<int>> coresPintadas(
  EstadoRosto estado,
  Emocao emocao, {
  double voz = 0,
  bool esperandoNome = false,
}) async {
  final animador = AnimadorRosto(nivelVoz: () => voz)
    ..estado = estado
    ..emocao = emocao
    ..esperandoNome = esperandoNome;
  for (var i = 0; i < 180; i++) {
    animador.avancar(1 / 60);
  }
  const largura = 240, altura = 160;
  final gravador = ui.PictureRecorder();
  PintorRosto(
    animador,
  ).paint(ui.Canvas(gravador), const ui.Size(largura + 0.0, altura + 0.0));
  final imagem = await gravador.endRecording().toImage(largura, altura);
  final dados = await imagem.toByteData(
    format: ui.ImageByteFormat.rawStraightRgba,
  );
  final cores = <int>{};
  final bytes = dados!.buffer.asUint8List();
  for (var i = 0; i < bytes.length; i += 4) {
    if (bytes[i + 3] == 0) continue; // fundo (transparente; na tela, preto)
    cores.add(bytes[i] << 16 | bytes[i + 1] << 8 | bytes[i + 2]);
  }
  animador.dispose();
  return cores;
}

const branco = 0xFFFFFF;
