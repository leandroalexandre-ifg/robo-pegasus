import 'dart:async';
import 'dart:io';

import 'package:camera/camera.dart';
import 'package:flutter/foundation.dart';

/// Falha ao tirar as fotos; [motivo] vai no `camera_error`.
class FalhaCamera implements Exception {
  const FalhaCamera(this.motivo);

  /// `sem_permissao`, `sem_camera` ou `falha`.
  final String motivo;

  @override
  String toString() => 'FalhaCamera($motivo)';
}

/// Câmera frontal, ligada só quando o servidor pede fotos (visão sob demanda)
/// e desligada logo depois. Nada fica guardado no tablet: cada foto é lida e o
/// arquivo temporário é apagado.
class Olhos {
  CameraDescription? _frontal;

  /// Procura a câmera frontal (sem ligá-la). Verdadeiro se houver.
  Future<bool> procurar() async {
    try {
      final cameras = await availableCameras();
      _frontal =
          cameras
              .where((c) => c.lensDirection == CameraLensDirection.front)
              .firstOrNull ??
          cameras.firstOrNull;
    } on Object catch (e) {
      debugPrint('[Olhos] sem câmera: $e');
      _frontal = null;
    }
    return _frontal != null;
  }

  bool _ocupado = false;

  /// Liga a câmera, tira [quadros] fotos com [intervalo] entre elas e
  /// desliga. Devolve os JPEG, na ordem.
  Future<List<Uint8List>> fotografar(int quadros, Duration intervalo) async {
    final camera = _frontal;
    if (camera == null) throw const FalhaCamera('sem_camera');
    if (_ocupado) throw const FalhaCamera('falha');
    _ocupado = true;
    final controle = CameraController(
      camera,
      ResolutionPreset.medium, // ~720x480: o servidor reduz a 512 px
      enableAudio: false,
      imageFormatGroup: ImageFormatGroup.jpeg,
    );
    try {
      await controle.initialize();
      await controle.setFlashMode(FlashMode.off);
      // A exposição automática leva um instante para se ajustar: sem isso a
      // primeira foto sai escura.
      await Future<void>.delayed(const Duration(milliseconds: 300));
      final fotos = <Uint8List>[];
      for (var i = 0; i < quadros; i++) {
        if (i > 0) await Future<void>.delayed(intervalo);
        final arquivo = await controle.takePicture();
        fotos.add(await arquivo.readAsBytes());
        unawaited(_apagar(arquivo.path));
      }
      return fotos;
    } on CameraException catch (e) {
      debugPrint('[Olhos] ${e.code}: ${e.description}');
      final negada =
          e.code.contains('AccessDenied') || e.code.contains('Permission');
      throw FalhaCamera(negada ? 'sem_permissao' : 'falha');
    } finally {
      _ocupado = false;
      await controle.dispose();
    }
  }

  static Future<void> _apagar(String caminho) async {
    try {
      await File(caminho).delete();
    } on Object {
      // Arquivo temporário: o sistema limpa o cache de qualquer jeito.
    }
  }
}
