import '../conexao/protocolo.dart';

/// Estados do rosto. `desconectado` existe só no app.
///
/// Os estados mudam só a forma do rosto (ver Expressao.para); a cor é sempre
/// a mesma, [PintorRosto.cor].
enum EstadoRosto { ocioso, ouvindo, pensando, falando, desconectado }

/// Decide o que o rosto mostra a partir do que o app sabe.
///
/// - [microfone]: o app está captando e enviando áudio.
/// - [aguardandoEscuta]: o app pediu `listen_start` e o servidor ainda não
///   confirmou com `state "ouvindo"`.
/// - [tocando]: ainda há áudio da resposta tocando ou na fila. O servidor
///   avisa `ocioso` quando termina de enviar, mas o tablet pode continuar
///   falando por alguns segundos.
EstadoRosto estadoExibido({
  required bool conectado,
  required bool microfone,
  required bool aguardandoEscuta,
  required bool tocando,
  required EstadoServidor servidor,
}) {
  if (!conectado || servidor == EstadoServidor.desconectado) {
    return EstadoRosto.desconectado;
  }
  if (microfone) return EstadoRosto.ouvindo;
  if (aguardandoEscuta) return EstadoRosto.pensando;
  if (tocando) return EstadoRosto.falando;
  return switch (servidor) {
    EstadoServidor.ocioso => EstadoRosto.ocioso,
    // Microfone já desligado, à espera do `pensando` do servidor.
    EstadoServidor.ouvindo => EstadoRosto.pensando,
    EstadoServidor.pensando => EstadoRosto.pensando,
    EstadoServidor.falando => EstadoRosto.falando,
    EstadoServidor.desconectado => EstadoRosto.desconectado,
  };
}
