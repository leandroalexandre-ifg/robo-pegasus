import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:robo_pegasus/conexao/protocolo.dart';
import 'package:robo_pegasus/rosto/estado_rosto.dart';
import 'package:robo_pegasus/rosto/pintor_rosto.dart';
import 'package:robo_pegasus/rosto/rosto.dart';

import 'cores_rosto.dart';

EstadoRosto _exibido({
  bool conectado = true,
  bool microfone = false,
  bool aguardandoEscuta = false,
  bool tocando = false,
  EstadoServidor servidor = EstadoServidor.ocioso,
}) => estadoExibido(
  conectado: conectado,
  microfone: microfone,
  aguardandoEscuta: aguardandoEscuta,
  tocando: tocando,
  servidor: servidor,
);

void main() {
  test('sem conexão é desconectado, mesmo tocando', () {
    expect(_exibido(conectado: false, tocando: true), EstadoRosto.desconectado);
  });

  test('servidor de linguagem fora do ar é desconectado', () {
    expect(
      _exibido(microfone: true, servidor: EstadoServidor.desconectado),
      EstadoRosto.desconectado,
    );
  });

  test('microfone ligado é ouvindo, antes da confirmação do servidor', () {
    expect(
      _exibido(
        microfone: true,
        aguardandoEscuta: true,
        servidor: EstadoServidor.falando,
      ),
      EstadoRosto.ouvindo,
    );
  });

  test('continua falando enquanto toca, mesmo com o servidor ocioso', () {
    expect(_exibido(tocando: true), EstadoRosto.falando);
  });

  test('escuta encerrada à espera do servidor é pensando', () {
    expect(_exibido(servidor: EstadoServidor.ouvindo), EstadoRosto.pensando);
    expect(_exibido(aguardandoEscuta: true), EstadoRosto.pensando);
  });

  test('segue o servidor nos demais casos', () {
    expect(_exibido(), EstadoRosto.ocioso);
    expect(_exibido(servidor: EstadoServidor.pensando), EstadoRosto.pensando);
    expect(_exibido(servidor: EstadoServidor.falando), EstadoRosto.falando);
  });

  testesDeCor();
}

void testesDeCor() {
  testWidgets('olhos e boca são brancos em todos os estados', (tester) async {
    expect(PintorRosto.cor, const Color(0xFFFFFFFF));
    for (final estado in EstadoRosto.values) {
      final cores = await tester.runAsync(
        () => coresPintadas(estado, Emocao.neutro, voz: 0.6),
      );
      expect(cores, isNotEmpty, reason: estado.name);
      expect(cores, {branco}, reason: estado.name);
    }
  });

  testWidgets('esperando o nome e conversando também são brancos', (
    tester,
  ) async {
    // Esperando o nome: ocioso relaxado; conversando: ouvindo atento.
    for (final estado in [EstadoRosto.ocioso, EstadoRosto.ouvindo]) {
      final cores = await tester.runAsync(
        () => coresPintadas(estado, Emocao.feliz),
      );
      expect(cores, {branco}, reason: estado.name);
    }
  });

  testWidgets('o sinal de espera do nome é branco e pulsa', (tester) async {
    final cores = await tester.runAsync(
      () =>
          coresPintadas(EstadoRosto.ocioso, Emocao.neutro, esperandoNome: true),
    );
    expect(cores, {branco});
  });

  testWidgets('o rosto não desenha texto', (tester) async {
    for (final estado in EstadoRosto.values) {
      await tester.pumpWidget(
        MaterialApp(
          home: Rosto(estado: estado, emocao: Emocao.triste),
        ),
      );
      expect(find.byType(Text), findsNothing, reason: estado.name);
      expect(find.byType(RichText), findsNothing, reason: estado.name);
    }
    await tester.pumpWidget(const SizedBox());
  });
}
