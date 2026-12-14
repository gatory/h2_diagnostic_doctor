// One control's command: send it, know while it's on its way, and keep the bridge's newest reply.
//
//   const volume = useCommand(ctx, 'set_volume')
//   volume.send({ volume: 40 })          // ignored while the controls are off (the bridge queues the rest)
//   volume.sending, volume.reply         // reply: the last ReplyMessage, or null

import { useCallback, useState } from 'react'
import type { BridgeClient } from '../../bridge/BridgeClient'
import type { CommandArgs, CommandName, ReplyMessage } from '../../bridge/protocol'

/** What every control needs to send: the client, and whether commands are possible now. */
export type CommandContext = {
  client: BridgeClient | null
  ready: boolean // connected to a live bridge that takes commands
}

export function useCommand<N extends CommandName>(ctx: CommandContext, name: N) {
  const [sending, setSending] = useState(false)
  const [reply, setReply] = useState<ReplyMessage | null>(null)
  const { client, ready } = ctx
  const send = useCallback(
    async (args: CommandArgs[N]): Promise<ReplyMessage | null> => {
      if (!client || !ready) return null
      setSending(true)
      try {
        const answer = await client.send(name, args)
        setReply(answer)
        return answer
      } finally {
        setSending(false)
      }
    },
    [client, ready, name],
  )
  return { send, sending, reply }
}
