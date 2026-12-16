import 'dart:collection';
import 'dart:math' as math;
import 'dart:typed_data';

/// Percebe quando a pessoa começa a falar por cima do robô.
///
/// Recebe cada bloco de 20 ms do microfone enquanto o robô fala, com o volume
/// da voz dele naquele instante. O microfone também capta a voz do robô (o
/// cancelamento de eco do Android tira a maior parte, não tudo), então só conta
/// como fala o bloco bem mais forte que o eco esperado: acima de [limiarMinimo]
/// e de [fatorEco] vezes o volume do robô. Fala tem pausas entre as sílabas:
/// a contagem sobe com bloco forte e desce com bloco fraco, e a interrupção
/// vale quando chega a [blocosFala].
///
/// Guarda os últimos [blocosGuardados] blocos: o começo da fala, ouvido antes
/// da decisão, vai ao servidor junto com o resto.
class DetectorInterrupcao {
  DetectorInterrupcao({
    this.limiarMinimo = 0.03,
    this.fatorEco = 1.0,
    this.blocosFala = 12,
    this.blocosGuardados = 25,
  });

  final double limiarMinimo;
  final double fatorEco;
  final int blocosFala;
  final int blocosGuardados;

  final _recentes = Queue<Uint8List>();
  int _contagem = 0;

  /// Maior volume do microfone e do robô desde a última leitura (para o log
  /// de calibração).
  double picoMicrofone = 0;
  double picoRobo = 0;

  /// Processa um bloco; verdadeiro quando a pessoa está falando por cima.
  bool processar(Uint8List bloco, double nivelRobo) {
    _recentes.add(bloco);
    while (_recentes.length > blocosGuardados) {
      _recentes.removeFirst();
    }
    final volume = rmsPcm16(bloco);
    picoMicrofone = math.max(picoMicrofone, volume);
    picoRobo = math.max(picoRobo, nivelRobo);
    final limiar = math.max(limiarMinimo, fatorEco * nivelRobo);
    _contagem = volume > limiar ? _contagem + 1 : math.max(0, _contagem - 1);
    return _contagem >= blocosFala;
  }

  /// Os blocos guardados, do mais antigo ao mais novo; zera o detector.
  List<Uint8List> tomarRecentes() {
    final blocos = List<Uint8List>.of(_recentes);
    limpar();
    return blocos;
  }

  void limpar() {
    _recentes.clear();
    _contagem = 0;
  }
}

/// Volume (RMS, 0 a 1) de um bloco PCM 16 bits mono.
double rmsPcm16(Uint8List bloco) {
  final amostras = bloco.length ~/ 2;
  if (amostras == 0) return 0;
  final dados = ByteData.sublistView(bloco);
  var soma = 0.0;
  for (var i = 0; i < amostras; i++) {
    final v = dados.getInt16(2 * i, Endian.little) / 32768.0;
    soma += v * v;
  }
  return math.sqrt(soma / amostras);
}
