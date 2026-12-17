import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:record/record.dart';
import 'package:robo_pegasus/audio/gravacao.dart';
import 'package:robo_pegasus/audio/perfil_captura.dart';
import 'package:robo_pegasus/config/config.dart';
import 'package:robo_pegasus/config/tela_config.dart';
import 'package:robo_pegasus/main.dart';

/// [n] blocos de 20 ms com amplitude [amp] (0 é silêncio).
Uint8List _pcm(int n, int amp) {
  final dados = ByteData(n * 640);
  for (var i = 0; i < n * 320; i++) {
    dados.setInt16(i * 2, i.isEven ? amp : -amp, Endian.little);
  }
  return dados.buffer.asUint8List();
}

void main() {
  group('perfis de captura', () {
    test('só A, B, D e E, com a A como padrão', () {
      expect(PerfilCaptura.values.map((p) => p.codigo), ['A', 'B', 'D', 'E']);
      expect(PerfilCaptura.padrao, PerfilCaptura.a);
      expect(PerfilCaptura.doCodigo('X'), PerfilCaptura.a);
      expect(PerfilCaptura.doCodigo(null), PerfilCaptura.a);
      expect(PerfilCaptura.doCodigo('E'), PerfilCaptura.e);
    });

    test('a A é a configuração de sempre', () {
      final c = PerfilCaptura.a.configuracao();
      expect(c.encoder, AudioEncoder.pcm16bits);
      expect(c.sampleRate, 16000);
      expect(c.numChannels, 1);
      expect(c.echoCancel, isTrue);
      expect(c.noiseSuppress, isFalse);
      expect(c.autoGain, isFalse);
      expect(c.androidConfig.audioSource, AndroidAudioSource.voiceRecognition);
    });

    test('B sem efeitos, D com os três, E pela comunicação', () {
      final b = PerfilCaptura.b.configuracao();
      expect(
        [b.echoCancel, b.noiseSuppress, b.autoGain],
        [false, false, false],
      );
      final d = PerfilCaptura.d.configuracao();
      expect([d.echoCancel, d.noiseSuppress, d.autoGain], [true, true, true]);
      expect(
        PerfilCaptura.e.configuracao().androidConfig.audioSource,
        AndroidAudioSource.voiceCommunication,
      );
    });
  });

  group('microfone USB-C', () {
    const interno = InputDevice(
      id: '1',
      label: 'interno',
      type: InputDeviceType.builtIn,
    );
    const usb = InputDevice(
      id: '2',
      label: 'USB Mic',
      type: InputDeviceType.usb,
    );

    test('usa o USB quando há um', () {
      expect(microfoneUsb([interno, usb]), usb);
      expect(PerfilCaptura.a.configuracao(usb).device, usb);
    });

    test('sem USB, o padrão do Android', () {
      expect(microfoneUsb([interno]), isNull);
      expect(microfoneUsb(const []), isNull);
      expect(PerfilCaptura.a.configuracao().device, isNull);
    });
  });

  group('WAV e silêncio', () {
    test('cabeçalho RIFF de 16 kHz, mono, 16 bits', () {
      final wav = montarWav(Uint8List(640));
      final d = ByteData.sublistView(wav);
      expect(String.fromCharCodes(wav.sublist(0, 4)), 'RIFF');
      expect(String.fromCharCodes(wav.sublist(8, 12)), 'WAVE');
      expect(d.getUint16(22, Endian.little), 1);
      expect(d.getUint32(24, Endian.little), 16000);
      expect(d.getUint16(34, Endian.little), 16);
      expect(d.getUint32(40, Endian.little), 640);
      expect(wav.length, 44 + 640);
    });

    test('tira o silêncio das pontas e deixa a margem', () {
      final pcm = Uint8List.fromList([
        ..._pcm(50, 0),
        ..._pcm(25, 8000),
        ..._pcm(50, 0),
      ]);
      // 25 blocos de fala + 15 de margem de cada lado.
      expect(aparar(pcm).length, (25 + 30) * 640);
      expect(aparar(_pcm(40, 0)), isEmpty);
    });
  });

  group('gravação de teste', () {
    late Directory pasta;
    late GravacaoTeste g;

    setUp(() {
      pasta = Directory.systemTemp.createTempSync('gravacoes');
      g = GravacaoTeste(
        pasta: () async => pasta,
        agora: () => DateTime(2026, 12, 17, 15, 30, 12),
      );
    });

    tearDown(() {
      g.desativar();
      if (pasta.existsSync()) pasta.deleteSync(recursive: true);
    });

    test('desligada, não grava nada', () async {
      g.bloco(_pcm(50, 8000));
      expect(await g.cortar('oi', captura: 'A', microfone: 'interno'), isNull);
      expect(await g.contar(), 0);
    });

    test('ligada, grava WAV e texto só no tablet', () async {
      g.ativar();
      g.bloco(_pcm(10, 0));
      g.bloco(_pcm(40, 8000));
      final wav = await g.cortar(
        'onde fica a biblioteca',
        captura: 'D',
        microfone: 'USB Mic',
      );
      expect(wav, isNotNull);
      expect(wav!.path, endsWith('fala-20261217-153012-001-D.wav'));
      final txt = File(wav.path.replaceAll('.wav', '.txt')).readAsStringSync();
      expect(txt, contains('captura=D'));
      expect(txt, contains('microfone=USB Mic'));
      expect(txt, contains('ouvido=onde fica a biblioteca'));
      expect(await g.contar(), 1);
      await g.apagarTudo();
      expect(await g.contar(), 0);
    });

    test(
      'nova fala descarta o áudio de antes; só silêncio não grava',
      () async {
        g.ativar();
        g.bloco(_pcm(40, 8000));
        g.novaFala();
        g.bloco(_pcm(40, 0));
        expect(await g.cortar('x', captura: 'A', microfone: 'interno'), isNull);
      },
    );

    test('guarda no máximo 30 s por fala', () async {
      g.ativar();
      for (var i = 0; i < 40 * 50; i++) {
        g.bloco(_pcm(1, 8000)); // 40 s
      }
      final wav = await g.cortar('x', captura: 'A', microfone: 'interno');
      expect(wav!.lengthSync(), 44 + GravacaoTeste.maxBytes);
    });

    test('desliga sozinha depois do limite', () {
      final curta = GravacaoTeste(
        pasta: () async => pasta,
        limite: const Duration(milliseconds: 10),
      );
      curta.ativar();
      expect(curta.ativa.value, isTrue);
      return Future<void>.delayed(const Duration(milliseconds: 50), () {
        expect(curta.ativa.value, isFalse);
      });
    });
  });

  group('tela', () {
    const config = Config(url: 'wss://exemplo/ws', token: 'x', deviceId: 't');

    Future<GravacaoTeste> abrir(WidgetTester tester, Directory pasta) async {
      final gravacao = GravacaoTeste(pasta: () async => pasta);
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) => TextButton(
              onPressed: () => editarConfig(
                context,
                config,
                teste: ControlesTeste(
                  microfone: ValueNotifier('USB Mic'),
                  gravacao: gravacao,
                ),
              ),
              child: const Text('abrir'),
            ),
          ),
        ),
      );
      await tester.tap(find.text('abrir'));
      await tester.pumpAndSettle();
      return gravacao;
    }

    testWidgets('a gravação só liga com o consentimento marcado', (
      tester,
    ) async {
      final pasta = Directory.systemTemp.createTempSync('gravacoes');
      addTearDown(() => pasta.deleteSync(recursive: true));
      final gravacao = await abrir(tester, pasta);
      expect(find.text('Microfone: USB Mic'), findsOneWidget);
      await tester.tap(find.byKey(const Key('gravacao')));
      await tester.pumpAndSettle();
      expect(find.text(textoConfirmacao), findsOneWidget);
      // Sem marcar, "Gravar" fica desligado.
      await tester.tap(find.byKey(const Key('gravar')));
      await tester.pumpAndSettle();
      expect(gravacao.ativa.value, isFalse);
      await tester.tap(find.byKey(const Key('consentimento')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('gravar')));
      await tester.pumpAndSettle();
      expect(gravacao.ativa.value, isTrue);
      gravacao.desativar();
    });

    testWidgets('o ponto vermelho aparece só gravando', (tester) async {
      final ativa = ValueNotifier(false);
      await tester.pumpWidget(
        MaterialApp(
          home: Stack(children: [PontoGravando(ativa: ativa)]),
        ),
      );
      expect(find.byKey(const Key('ponto-gravando')), findsNothing);
      ativa.value = true;
      await tester.pump();
      expect(find.byKey(const Key('ponto-gravando')), findsOneWidget);
    });
  });
}
