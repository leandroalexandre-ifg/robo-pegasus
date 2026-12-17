import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:robo_pegasus/config/config.dart';
import 'package:robo_pegasus/config/tela_config.dart';

const _config = Config(
  url: 'wss://exemplo/pegasus/ws',
  token: 'x',
  deviceId: 'tablet-01',
);

Future<void> _abrir(WidgetTester tester, ValueNotifier<String?> aviso) async {
  await tester.pumpWidget(
    MaterialApp(
      home: Builder(
        builder: (context) => TextButton(
          onPressed: () => editarConfig(context, _config, aviso: aviso),
          child: const Text('abrir'),
        ),
      ),
    ),
  );
  await tester.tap(find.text('abrir'));
  await tester.pumpAndSettle();
}

String _linha(WidgetTester tester) =>
    tester.widget<Text>(find.byKey(const Key('linha-estado'))).data!;

void main() {
  testWidgets('a linha de estado no topo mostra o aviso do robô', (
    tester,
  ) async {
    final aviso = ValueNotifier<String?>('Sem permissão para usar o microfone');
    await _abrir(tester, aviso);
    expect(_linha(tester), 'Sem permissão para usar o microfone');
    // No topo: acima do primeiro campo.
    expect(
      tester.getTopLeft(find.byKey(const Key('linha-estado'))).dy,
      lessThan(tester.getTopLeft(find.byType(TextFormField).first).dy),
    );
  });

  testWidgets('a linha acompanha o aviso enquanto o diálogo está aberto', (
    tester,
  ) async {
    final aviso = ValueNotifier<String?>(null);
    await _abrir(tester, aviso);
    expect(_linha(tester), LinhaEstado.semAvisos);
    aviso.value = 'Olhando…';
    await tester.pump();
    expect(_linha(tester), 'Olhando…');
    aviso.value = 'Token inválido';
    await tester.pump();
    expect(_linha(tester), 'Token inválido');
  });
}
