// Which computer runs the bridge: a Robot / This computer toggle, and for Robot an IP field
// (Apply or Enter, Reset). A refused IP shows why and changes nothing.
// While ?bridge= is in the page URL it wins, so the toggle is replaced by a note saying so;
// a ?bridge= that was refused is named above the toggle with the reason.

import { useEffect, useState } from 'react'
import { Row, Segmented, type Option } from './controls'
import { BRIDGE_PORT, DEFAULT_ROBOT_HOST, type BridgeAddress, type BridgeChoice } from './settings'

const CHOICES: Option<BridgeChoice>[] = [
  { value: 'robot', label: 'Robot' },
  { value: 'local', label: 'This computer' },
]

export function AddressField({ address }: { address: BridgeAddress }) {
  if (address.fromQuery) {
    return (
      <div className="grid gap-2">
        <input value={address.url} readOnly aria-label="Bridge address" className={`${FIELD} text-placeholder`} />
        <p className="m-0 text-sm text-placeholder">
          Set by <Code>?bridge=</Code> in the page's URL. Remove it from the URL to choose here.
        </p>
      </div>
    )
  }

  return (
    <div className="grid gap-4">
      {address.refusedQuery && (
        <p role="alert" className="m-0 text-sm text-on-surface">
          <Code>{`?bridge=${address.refusedQuery.value}`}</Code> in the page's URL was ignored: {address.refusedQuery.why}.
          Using the choice below.
        </p>
      )}
      <Row label="Runs on">
        <Segmented label="Bridge runs on" value={address.choice} options={CHOICES} onChange={address.setChoice} />
      </Row>
      {address.choice === 'robot' && (
        <Row label="Robot IP">
          <HostField address={address} />
        </Row>
      )}
      <p className="m-0 text-sm text-placeholder">
        Connects to <Code>{address.url}</Code>.{' '}
        {address.choice === 'robot'
          ? 'For h2-doctor server running on the robot.'
          : `For h2-doctor server running on the computer showing this page (e.g. a replay).`}
      </p>
    </div>
  )
}

function HostField({ address }: { address: BridgeAddress }) {
  const [text, setText] = useState(address.robotHost)
  const [problem, setProblem] = useState<string | null>(null)
  useEffect(() => setText(address.robotHost), [address.robotHost]) // after Apply/Reset, show what's used

  const reset = () => {
    setProblem(null)
    address.resetHost()
    setText(DEFAULT_ROBOT_HOST) // also when the host didn't change
  }

  const changed = text.trim() !== address.robotHost
  return (
    <div className="grid gap-2">
      <form
        className="flex gap-2"
        onSubmit={(event) => {
          event.preventDefault() // Enter applies
          setProblem(address.applyHost(text))
        }}
      >
        <input
          value={text}
          onChange={(event) => {
            setText(event.target.value)
            setProblem(null)
          }}
          aria-label="Robot IP"
          aria-invalid={problem !== null}
          spellCheck={false}
          autoComplete="off"
          placeholder={DEFAULT_ROBOT_HOST}
          className={`${FIELD} flex-1 text-on-surface`}
        />
        <button
          type="submit"
          disabled={!changed}
          className="cursor-pointer rounded-xs border-0 bg-primary px-5 text-sm font-medium text-white
            disabled:cursor-default disabled:opacity-40"
        >
          Apply
        </button>
        <button
          type="button"
          onClick={reset}
          disabled={!address.hostSaved}
          className="cursor-pointer rounded-xs border-0 bg-tint px-4 text-sm text-on-surface
            disabled:cursor-default disabled:opacity-40"
        >
          Reset
        </button>
      </form>
      {problem ? (
        <p role="alert" className="m-0 text-sm text-on-surface">
          {problem}
        </p>
      ) : (
        <p className="m-0 text-sm text-placeholder">
          {address.hostSaved
            ? `Remembered in this browser. Reset goes back to ${DEFAULT_ROBOT_HOST}.`
            : `Port ${BRIDGE_PORT} is added. Only change this if the robot's IP changed.`}
        </p>
      )}
    </div>
  )
}

function Code({ children }: { children: string }) {
  return <code className="font-mono break-all">{children}</code>
}

const FIELD = 'h-9 min-w-0 rounded-xs border border-divider bg-tint px-3 font-mono text-sm outline-none focus:border-primary'
