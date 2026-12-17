import 'package:flutter/material.dart';
import 'package:flutter/scheduler.dart';

import '../conexao/protocolo.dart';
import 'animador.dart';
import 'estado_rosto.dart';
import 'pintor_rosto.dart';

/// O rosto animado em tela cheia: só olhos e boca, desenhados quadro a quadro.
/// Nenhum texto é desenhado (a fala e o estado chegam pelo protocolo, mas não
/// aparecem na tela).
class Rosto extends StatefulWidget {
  const Rosto({
    super.key,
    required this.estado,
    this.emocao = Emocao.neutro,
    this.nivelVoz,
    this.esperandoNome = false,
  });

  final EstadoRosto estado;
  final Emocao emocao;

  /// Volume da voz que está tocando (RMS, 0 a 1), lido a cada quadro.
  final double Function()? nivelVoz;

  /// Modo palavra: microfone aberto à espera do nome (sinal discreto).
  final bool esperandoNome;

  @override
  State<Rosto> createState() => _RostoState();
}

class _RostoState extends State<Rosto> with SingleTickerProviderStateMixin {
  late final AnimadorRosto _animador = AnimadorRosto(
    nivelVoz: () => widget.nivelVoz?.call() ?? 0,
  );
  late final Ticker _ticker = createTicker(_aoQuadro);
  Duration _ultimo = Duration.zero;

  @override
  void initState() {
    super.initState();
    _animador
      ..estado = widget.estado
      ..emocao = widget.emocao
      ..esperandoNome = widget.esperandoNome;
    _ticker.start();
  }

  @override
  void didUpdateWidget(Rosto antigo) {
    super.didUpdateWidget(antigo);
    _animador
      ..estado = widget.estado
      ..emocao = widget.emocao
      ..esperandoNome = widget.esperandoNome;
  }

  void _aoQuadro(Duration agora) {
    final dt = (agora - _ultimo).inMicroseconds / 1e6;
    _ultimo = agora;
    _animador.avancar(dt);
  }

  @override
  void dispose() {
    _ticker.dispose();
    _animador.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return RepaintBoundary(
      child: CustomPaint(
        painter: PintorRosto(_animador),
        child: const SizedBox.expand(),
      ),
    );
  }
}
