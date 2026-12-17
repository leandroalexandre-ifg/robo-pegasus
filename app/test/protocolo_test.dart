import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:robo_pegasus/conexao/protocolo.dart';

void main() {
  test('bloco de 20 ms a 16 kHz tem 640 bytes', () {
    expect(bytesPorBloco, 640);
  });

  test('hello leva a configuração de captura quando há uma', () {
    final json = jsonDecode(
      helloTablet(token: 'abc', deviceId: 'tablet-01', captura: 'D'),
    );
    expect(json['captura'], 'D');
    final sem = jsonDecode(helloTablet(token: 'abc', deviceId: 'tablet-01'));
    expect(sem.containsKey('captura'), isFalse);
  });

  test('hello do tablet segue docs/protocolo.md', () {
    final json = jsonDecode(helloTablet(token: 'abc', deviceId: 'tablet-01'));
    expect(json, {
      'type': 'hello',
      'version': 1,
      'token': 'abc',
      'device_id': 'tablet-01',
      'audio': {
        'format': 'pcm_s16le',
        'sample_rate': 16000,
        'channels': 1,
        'frame_ms': 20,
      },
    });
  });

  test('hello do servidor traz a taxa de saída', () {
    final msg = MensagemServidor.decodificar(
      '{"type":"hello","version":1,"session_id":"3f2c9a7e",'
      '"audio":{"format":"pcm_s16le","sample_rate":22050,"channels":1}}',
    );
    expect(msg, isA<HelloServidor>());
    expect((msg as HelloServidor).taxaSaida, 22050);
    expect(msg.sessionId, '3f2c9a7e');
    expect(msg.ativacao, Ativacao.toque); // sem o campo, vale toque
  });

  test('hello do servidor traz o modo de ativação', () {
    Ativacao ativacao(String valor) =>
        (MensagemServidor.decodificar(
                  '{"type":"hello","session_id":"x","activation":"$valor"}',
                )
                as HelloServidor)
            .ativacao;
    expect(ativacao('palavra'), Ativacao.palavra);
    expect(ativacao('toque'), Ativacao.toque);
    expect(ativacao('outro'), Ativacao.toque);
  });

  test('state, stt, tts_start, tts_end e error', () {
    final estado = MensagemServidor.decodificar(
      '{"type":"state","state":"pensando"}',
    );
    expect((estado as Estado).estado, EstadoServidor.pensando);
    expect(
      (MensagemServidor.decodificar('{"type":"state","state":"desconectado"}')
              as Estado)
          .estado,
      EstadoServidor.desconectado,
    );

    final stt = MensagemServidor.decodificar('{"type":"stt","text":"Olá"}');
    expect((stt as Stt).texto, 'Olá');

    final tts = MensagemServidor.decodificar(
      '{"type":"tts_start","text":"Oi!","sample_rate":22050}',
    );
    expect((tts as TtsStart).taxa, 22050);
    expect(tts.texto, 'Oi!');

    expect(MensagemServidor.decodificar('{"type":"tts_end"}'), isA<TtsEnd>());

    final erro = MensagemServidor.decodificar(
      '{"type":"error","message":"Falhou."}',
    );
    expect((erro as Erro).mensagem, 'Falhou.');
  });

  test('emotion com cada emoção', () {
    for (final e in Emocao.values) {
      final msg = MensagemServidor.decodificar(
        '{"type":"emotion","emotion":"${e.name}"}',
      );
      expect((msg as MudaEmocao).emocao, e);
    }
  });

  test('tipos, estados e campos desconhecidos são ignorados', () {
    expect(
      MensagemServidor.decodificar('{"type":"emotion","emotion":"eufórico"}'),
      isNull,
    );
    expect(MensagemServidor.decodificar('{"type":"novidade"}'), isNull);
    expect(
      MensagemServidor.decodificar('{"type":"conversation","state":"outro"}'),
      isNull,
    );
    expect(
      MensagemServidor.decodificar('{"type":"state","state":"dormindo"}'),
      isNull,
    );
    final msg = MensagemServidor.decodificar('{"type":"tts_end","extra":1}');
    expect(msg, isA<TtsEnd>());
  });

  test('JSON que não é objeto é erro de formato', () {
    expect(() => MensagemServidor.decodificar('[1,2]'), throwsFormatException);
  });

  test('conversation: conversando com prazo e esperando o nome', () {
    final conversando =
        MensagemServidor.decodificar(
              '{"type":"conversation","state":"conversando","timeout_ms":8000}',
            )
            as Conversa;
    expect(conversando.estado, EstadoConversa.conversando);
    expect(conversando.prazo, const Duration(seconds: 8));

    final esperando =
        MensagemServidor.decodificar(
              '{"type":"conversation","state":"esperando_nome"}',
            )
            as Conversa;
    expect(esperando.estado, EstadoConversa.esperandoNome);
    expect(esperando.prazo, isNull);
  });
}
