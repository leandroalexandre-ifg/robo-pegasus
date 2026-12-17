import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'config/config.dart';
import 'config/tela_config.dart';
import 'conexao/tls.dart';
import 'demo.dart';
import 'robo.dart';
import 'rosto/rosto.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await SystemChrome.setPreferredOrientations([
    DeviceOrientation.landscapeLeft,
    DeviceOrientation.landscapeRight,
  ]);
  await SystemChrome.setEnabledSystemUIMode(SystemUiMode.immersiveSticky);
  await Tls.iniciar(); // CA interna do wss://, antes de qualquer conexão
  if (modoDemo) {
    runApp(const AppPegasus(home: TelaDemo()));
    return;
  }
  final robo = Robo(await Config.carregar());
  runApp(AppPegasus(home: TelaRosto(robo: robo)));
  await robo.iniciar();
}

class AppPegasus extends StatelessWidget {
  const AppPegasus({super.key, required this.home});

  final Widget home;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Pegasus',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        brightness: Brightness.dark,
        scaffoldBackgroundColor: Colors.black,
        colorSchemeSeed: const Color(0xFF4FA3E0), // tela de configuração
      ),
      home: home,
    );
  }
}

/// Ponto vermelho discreto no canto enquanto a gravação de teste está
/// ligada: a única marca fora do rosto (aprovada em 2026-12-17), para quem
/// fala saber que está sendo gravado.
class PontoGravando extends StatelessWidget {
  const PontoGravando({super.key, required this.ativa});
  final ValueListenable<bool> ativa;

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<bool>(
      valueListenable: ativa,
      builder: (context, gravando, _) => gravando
          ? const Positioned(
              top: 16,
              right: 16,
              child: SizedBox.square(
                key: Key('ponto-gravando'),
                dimension: 12,
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    color: Color(0xCCE53935),
                    shape: BoxShape.circle,
                  ),
                ),
              ),
            )
          : const SizedBox.shrink(),
    );
  }
}

/// A única tela: o rosto em tela cheia. Tocar inicia ou encerra a escuta;
/// toque longo abre a configuração do servidor.
class TelaRosto extends StatelessWidget {
  const TelaRosto({super.key, required this.robo});

  final Robo robo;

  Future<void> _configurar(BuildContext context) async {
    final nova = await editarConfig(
      context,
      robo.config,
      aviso: robo.aviso,
      teste: ControlesTeste(microfone: robo.microfone, gravacao: robo.gravacao),
    );
    if (nova != null) await robo.trocarConfig(nova);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: robo.aoTocar,
        onLongPress: () => _configurar(context),
        child: Stack(
          fit: StackFit.expand,
          children: [
            ListenableBuilder(
              listenable: Listenable.merge([
                robo.estado,
                robo.emocao,
                robo.esperandoNome,
              ]),
              builder: (context, _) => Rosto(
                estado: robo.estado.value,
                emocao: robo.emocao.value,
                nivelVoz: robo.nivelVoz,
                esperandoNome: robo.esperandoNome.value,
              ),
            ),
            PontoGravando(ativa: robo.gravacao.ativa),
          ],
        ),
      ),
    );
  }
}
