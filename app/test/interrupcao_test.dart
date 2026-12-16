import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:robo_pegasus/audio/interrupcao.dart';

/// Bloco de 20 ms (320 amostras) de um seno com a amplitude dada (0 a 1).
Uint8List bloco(double amplitude) {
  final dados = ByteData(640);
  for (var i = 0; i < 320; i++) {
    final v = amplitude * math.sin(2 * math.pi * 200 * i / 16000);
    dados.setInt16(2 * i, (v * 32767).round(), Endian.little);
  }
  return dados.buffer.asUint8List();
}

void main() {
  test('rms de um seno é a amplitude sobre raiz de 2', () {
    expect(rmsPcm16(bloco(0.5)), closeTo(0.5 / math.sqrt2, 0.01));
    expect(rmsPcm16(Uint8List(0)), 0);
  });

  test('fala forte e contínua interrompe depois de blocosFala', () {
    final d = DetectorInterrupcao(blocosFala: 12);
    final resultados = [
      for (var i = 0; i < 12; i++) d.processar(bloco(0.3), 0),
    ];
    expect(resultados.last, isTrue);
    expect(resultados.take(11), everyElement(isFalse));
  });

  test('o eco da voz do robô não interrompe', () {
    final d = DetectorInterrupcao(fatorEco: 1.0);
    // Microfone com volume parecido com o da voz que toca.
    for (var i = 0; i < 100; i++) {
      expect(d.processar(bloco(0.1), 0.1), isFalse);
    }
  });

  test('ruído baixo não interrompe', () {
    final d = DetectorInterrupcao(limiarMinimo: 0.03);
    for (var i = 0; i < 100; i++) {
      expect(d.processar(bloco(0.02), 0), isFalse);
    }
  });

  test('pausas curtas entre sílabas não zeram a contagem', () {
    final d = DetectorInterrupcao(blocosFala: 12);
    var falou = false;
    for (var i = 0; i < 30 && !falou; i++) {
      falou = d.processar(bloco(i % 4 == 3 ? 0.0 : 0.3), 0);
    }
    expect(falou, isTrue);
  });

  test('guarda os últimos blocos para o começo da fala', () {
    final d = DetectorInterrupcao(blocosGuardados: 5);
    for (var i = 0; i < 8; i++) {
      d.processar(bloco(0.01), 0);
    }
    expect(d.tomarRecentes(), hasLength(5));
    expect(d.tomarRecentes(), isEmpty);
  });
}
