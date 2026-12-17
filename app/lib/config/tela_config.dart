import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import '../audio/gravacao.dart';
import '../audio/perfil_captura.dart';
import 'config.dart';

/// Diálogo para trocar o endereço do servidor, o token e o id do tablet.
/// Abre com um toque longo no rosto; não há botão visível.
///
/// Com [teste], mostra também os controles de teste do áudio: a
/// configuração de captura, o microfone em uso e a gravação de teste (que
/// liga e desliga na hora, sem precisar salvar).
///
/// No topo, uma linha de estado mostra o [aviso] do robô (sem permissão do
/// microfone, motivo da queda da conexão, "Olhando…"), para diagnóstico: o
/// rosto não desenha texto nenhum.
Future<Config?> editarConfig(
  BuildContext context,
  Config atual, {
  ValueListenable<String?>? aviso,
  ControlesTeste? teste,
}) {
  return showDialog<Config>(
    context: context,
    builder: (context) =>
        _DialogoConfig(atual: atual, aviso: aviso, teste: teste),
  );
}

/// O que a configuração precisa para os testes de áudio.
class ControlesTeste {
  const ControlesTeste({required this.microfone, required this.gravacao});
  final ValueListenable<String> microfone;
  final GravacaoTeste gravacao;
}

/// Texto do consentimento pedido a cada vez que a gravação liga.
const textoConsentimento =
    'As falas serão gravadas em áudio só neste tablet, para testar o '
    'reconhecimento de voz. Nada é enviado para fora além da conversa normal. '
    'A gravação desliga sozinha em 30 minutos ou no fim da conversa.';
const textoConfirmacao =
    'Tenho o consentimento de quem vai falar (e dos responsáveis, se for '
    'menor de idade).';

/// Pede o consentimento; verdadeiro só com a caixa marcada e "Gravar".
Future<bool> pedirConsentimento(BuildContext context) async {
  final ok = await showDialog<bool>(
    context: context,
    builder: (context) => const _DialogoConsentimento(),
  );
  return ok ?? false;
}

class _DialogoConsentimento extends StatefulWidget {
  const _DialogoConsentimento();

  @override
  State<_DialogoConsentimento> createState() => _DialogoConsentimentoState();
}

class _DialogoConsentimentoState extends State<_DialogoConsentimento> {
  bool _marcado = false;

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Gravar falas de teste'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Text(textoConsentimento),
          CheckboxListTile(
            key: const Key('consentimento'),
            value: _marcado,
            onChanged: (v) => setState(() => _marcado = v ?? false),
            title: const Text(textoConfirmacao),
            controlAffinity: ListTileControlAffinity.leading,
            contentPadding: EdgeInsets.zero,
          ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(false),
          child: const Text('Cancelar'),
        ),
        FilledButton(
          key: const Key('gravar'),
          onPressed: _marcado ? () => Navigator.of(context).pop(true) : null,
          child: const Text('Gravar'),
        ),
      ],
    );
  }
}

/// A linha de estado do topo da configuração; muda junto com o aviso.
class LinhaEstado extends StatelessWidget {
  const LinhaEstado({super.key, required this.aviso});
  final ValueListenable<String?> aviso;

  static const semAvisos = 'Sem avisos';

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    return ValueListenableBuilder<String?>(
      valueListenable: aviso,
      builder: (context, texto, _) {
        final tem = texto != null && texto.isNotEmpty;
        return Row(
          children: [
            Icon(
              tem ? Icons.info_outline : Icons.check_circle_outline,
              size: 18,
              color: tem ? cores.error : cores.outline,
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                tem ? texto : semAvisos,
                key: const Key('linha-estado'),
                style: TextStyle(color: tem ? cores.error : cores.outline),
              ),
            ),
          ],
        );
      },
    );
  }
}

class _DialogoConfig extends StatefulWidget {
  const _DialogoConfig({required this.atual, this.aviso, this.teste});
  final Config atual;
  final ValueListenable<String?>? aviso;
  final ControlesTeste? teste;

  @override
  State<_DialogoConfig> createState() => _DialogoConfigState();
}

class _DialogoConfigState extends State<_DialogoConfig> {
  final _form = GlobalKey<FormState>();
  late final _url = TextEditingController(text: widget.atual.url);
  late final _token = TextEditingController(text: widget.atual.token);
  late final _device = TextEditingController(text: widget.atual.deviceId);
  late PerfilCaptura _captura = widget.atual.captura;
  int? _gravadas;

  @override
  void initState() {
    super.initState();
    unawaited(_contar());
  }

  Future<void> _contar() async {
    final teste = widget.teste;
    if (teste == null) return;
    final n = await teste.gravacao.contar();
    if (mounted) setState(() => _gravadas = n);
  }

  Future<void> _gravar(bool ligar) async {
    final gravacao = widget.teste!.gravacao;
    if (!ligar) {
      gravacao.desativar();
      return;
    }
    if (await pedirConsentimento(context)) gravacao.ativar();
  }

  Future<void> _apagar() async {
    await widget.teste!.gravacao.apagarTudo();
    await _contar();
  }

  @override
  void dispose() {
    _url.dispose();
    _token.dispose();
    _device.dispose();
    super.dispose();
  }

  void _salvar() {
    if (!_form.currentState!.validate()) return;
    Navigator.of(context).pop(
      Config(
        url: _url.text.trim(),
        token: _token.text.trim(),
        deviceId: _device.text.trim(),
        captura: _captura,
      ),
    );
  }

  List<Widget> _controlesTeste(ControlesTeste teste) => [
    const SizedBox(height: 16),
    DropdownButtonFormField<PerfilCaptura>(
      key: const Key('captura'),
      initialValue: _captura,
      isExpanded: true,
      decoration: const InputDecoration(labelText: 'Captura (teste)'),
      items: [
        for (final p in PerfilCaptura.values)
          DropdownMenuItem(
            value: p,
            child: Text(
              '${p.codigo}: ${p.descricao}',
              overflow: TextOverflow.ellipsis,
            ),
          ),
      ],
      onChanged: (p) => setState(() => _captura = p ?? _captura),
    ),
    const SizedBox(height: 8),
    ValueListenableBuilder<String>(
      valueListenable: teste.microfone,
      builder: (context, nome, _) => Align(
        alignment: Alignment.centerLeft,
        child: Text('Microfone: $nome', key: const Key('microfone')),
      ),
    ),
    ValueListenableBuilder<bool>(
      valueListenable: teste.gravacao.ativa,
      builder: (context, gravando, _) => SwitchListTile(
        key: const Key('gravacao'),
        value: gravando,
        onChanged: _gravar,
        title: const Text('Gravar falas de teste'),
        contentPadding: EdgeInsets.zero,
      ),
    ),
    Row(
      children: [
        Expanded(
          child: Text(
            _gravadas == null ? '' : 'Falas gravadas no tablet: $_gravadas',
          ),
        ),
        TextButton(
          key: const Key('apagar-gravacoes'),
          onPressed: (_gravadas ?? 0) > 0 ? _apagar : null,
          child: const Text('Apagar gravações'),
        ),
      ],
    ),
  ];

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Servidor'),
      content: Form(
        key: _form,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (widget.aviso != null) ...[
                LinhaEstado(aviso: widget.aviso!),
                const SizedBox(height: 8),
              ],
              TextFormField(
                controller: _url,
                decoration: const InputDecoration(
                  labelText: 'Endereço',
                  hintText: 'ws://192.168.0.10:8000/ws',
                ),
                keyboardType: TextInputType.url,
                autocorrect: false,
                validator: (v) => Config.validarUrl(v ?? ''),
              ),
              TextFormField(
                controller: _token,
                decoration: const InputDecoration(labelText: 'Token'),
                obscureText: true,
                autocorrect: false,
              ),
              TextFormField(
                controller: _device,
                decoration: const InputDecoration(
                  labelText: 'Identificação do tablet',
                ),
                autocorrect: false,
                validator: (v) =>
                    (v ?? '').trim().isEmpty ? 'Dê um nome ao tablet' : null,
              ),
              if (widget.teste != null) ..._controlesTeste(widget.teste!),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Cancelar'),
        ),
        FilledButton(onPressed: _salvar, child: const Text('Salvar')),
      ],
    );
  }
}
