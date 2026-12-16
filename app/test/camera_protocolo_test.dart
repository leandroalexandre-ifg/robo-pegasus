import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:robo_pegasus/conexao/protocolo.dart';

void main() {
  test('hello só diz que tem câmera quando tem', () {
    final sem = jsonDecode(helloTablet(token: 't', deviceId: 'd')) as Map;
    expect(sem.containsKey('camera'), isFalse);
    final com = jsonDecode(
      helloTablet(token: 't', deviceId: 'd', camera: true),
    );
    expect((com as Map)['camera'], isTrue);
  });

  test('camera_request vira PedidoCamera com limites', () {
    final m = MensagemServidor.decodificar(
      '{"type":"camera_request","id":"ab12","frames":9,"interval_ms":300}',
    );
    expect(m, isA<PedidoCamera>());
    final p = m! as PedidoCamera;
    expect(p.id, 'ab12');
    expect(p.quadros, 4); // o servidor aceita no máximo 4
    expect(p.intervalo, const Duration(milliseconds: 300));
  });

  test('camera_request sem id é ignorado', () {
    expect(
      MensagemServidor.decodificar('{"type":"camera_request","frames":1}'),
      isNull,
    );
  });

  test('camera_frames leva as fotos em base64, na ordem', () {
    final fotos = [
      Uint8List.fromList([1, 2, 3]),
      Uint8List.fromList([4, 5]),
    ];
    final json = jsonDecode(cameraFrames('ab12', fotos)) as Map;
    expect(json['type'], 'camera_frames');
    expect(json['id'], 'ab12');
    expect(json['frames'], [
      base64Encode([1, 2, 3]),
      base64Encode([4, 5]),
    ]);
  });

  test('camera_error leva o motivo', () {
    expect(jsonDecode(cameraError('ab12', 'sem_permissao')), {
      'type': 'camera_error',
      'id': 'ab12',
      'reason': 'sem_permissao',
    });
  });
}
