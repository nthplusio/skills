// Before each turn, asks the orchestrating-work recorder whether this thread is a lead, idle or not, and
// appends its pointer, or a recovery fault, to the turn, so a lead whose context was compacted finds its
// role again. After each normal turn it asks whether the lead stopped with actionable work and, if so,
// counts consecutive recoveries at the same progress point. A pause request or a cancelled turn suspends recovery.
import type { PluginAPI, ShellResult, ThreadID, ToolCallResult } from '@ampcode/plugin'

export const description = 'Restore orchestration context, check lead experiments before execution and resume opted-in runs with actionable work.'

// Set this to the installed skill's scripts/run.py, relative to the repository root or absolute.
const RUN_PY = 'skills/scoussens-skills/orchestrating-work/scripts/run.py'
const HOOK_PROTOCOL = 2
const manual = 'Orchestrating-work recovery fault: manual-only recovery. Check the installed hook and diagnostic storage, then run resume. Do not retry automatically.'
const marker = '[orchestrating-work:watchdog] '
const pause = /^\s*(?:please\s+)?(?:pause|stop|cancel)(?:\s+(?:this|the))?(?:\s+(?:run|orchestration|watchdog))?(?:[.,!]|\s*$)/i
const gap = 'Orchestration intake check unavailable. Allowed this call. Run resume and inspect next.intake before starting new work.'

async function check(call: Promise<ShellResult>, timeout: number): Promise<ToolCallResult | 'preview' | undefined> {
	let timer: ReturnType<typeof setTimeout> | undefined
	try {
		const { exitCode, stdout } = await Promise.race([call, new Promise<never>((_, reject) => {
			timer = setTimeout(reject, timeout)
		})])
		const reply: unknown = JSON.parse(stdout)
		if (!reply || typeof reply !== 'object' || !('state' in reply)) return
		if (exitCode === 0 && (reply.state === 'not-lead' || reply.state === 'clear')) return { action: 'allow' }
		if (exitCode === 2 && reply.state === 'unknown' && 'beforeResume' in reply && reply.beforeResume === true) return 'preview'
		if (exitCode === 1 && reply.state === 'pending' && 'requests' in reply && Array.isArray(reply.requests)
			&& typeof reply.requests[0] === 'string' && reply.requests[0] && 'message' in reply
			&& typeof reply.message === 'string' && reply.message.includes(reply.requests[0])) {
			return { action: 'reject-and-continue', message: reply.message }
		}
	} finally {
		clearTimeout(timer)
	}
}

export default function (amp: PluginAPI) {
	// An event ID identifies the range to check, never the speaker. One plugin can serve several threads.
	const turns = new Map<ThreadID, { id: string; preview?: ReturnType<typeof check> }>()
	amp.on('agent.start', async (event, ctx) => {
		turns.delete(event.thread.id)
		const root = ctx.system.workspaceRoot ? amp.helpers.filePathFromURI(ctx.system.workspaceRoot) : '.'
		const script = RUN_PY.startsWith('/') ? RUN_PY : `${root}/${RUN_PY}`
		const guard = script.replace(/scripts\/run\.py$/, 'assets/hooks/diagnostics.py')
		try {
			if (pause.test(event.message)) {
				const paused = await ctx.$`python3 -B ${guard} ${script} ${root} ${event.thread.id} Amp pause ${HOOK_PROTOCOL}`
				if (paused.exitCode !== 0) return { message: { content: manual, display: true } }
			}
			const result = await ctx.$`python3 -B ${guard} ${script} ${root} ${event.thread.id} Amp entry ${HOOK_PROTOCOL}`
			if (result.exitCode !== 0) return { message: { content: manual, display: true } }
			const pointer = result.stdout.trim()
			if (!pointer) return {}
			turns.set(event.thread.id, { id: String(event.id) })
			// A relay can have the same words. Only the recorder's export lookup can establish authority.
			const hint = /^(?:Cancel goal|Allow|Deny|Revoke) /.test(event.message)
				? `\nCheck the owner's original with python3 -B ${script.replace(/run\.py$/, 'intake.py')} amp-sources <workspace>. Use its ID and author, never a relay.`
				: ''
			return { message: { content: pointer + hint, display: false } }
		} catch {
			return { message: { content: manual, display: true } }
		}
	})

	amp.on('tool.call', async (event, ctx) => {
		const thread = event.thread.id
		const turn = turns.get(thread)
		if (!turn) return { action: 'allow' }
		try {
			const shell = amp.helpers.shellCommandFromToolCall(event)
			const paths = shell ? null : amp.helpers.filesModifiedByToolCall(event)
			if (!shell && !paths && !/^(edit_file|create_file|apply_patch|write|edit|multiedit|notebookedit)$/i.test(event.tool)) {
				return { action: 'allow' }
			}
			const root = ctx.system.workspaceRoot ? amp.helpers.filePathFromURI(ctx.system.workspaceRoot) : '.'
			const script = RUN_PY.startsWith('/') ? RUN_PY : `${root}/${RUN_PY}`
			const intake = script.replace(/run\.py$/, 'intake.py')
			const payload = JSON.stringify(shell ? { command: shell.command, cwd: shell.dir ?? root }
				: { paths: paths?.map(uri => amp.helpers.filePathFromURI(uri)) ?? [] })
			let result = await check(ctx.$`python3 -B ${intake} pending --root ${root} --handle ${thread} --message-id ${turn.id} --recorded --tool ${payload}`, 1500)
			if (result === 'preview') {
				// A probe before resume needs a fresh read. Share it only until this event reaches the cursor.
				turn.preview ??= check(ctx.$`python3 -B ${intake} pending --root ${root} --handle ${thread} --message-id ${turn.id} --tool ${'{}'}`, 8000)
				result = await turn.preview
			}
			if (result && result !== 'preview') return result
		} catch {
			// Never turn a missing interpreter, timeout or malformed receipt into a lockout.
		}
		amp.logger.log(gap)
		await ctx.ui?.notify(gap).catch(() => {})
		return { action: 'allow' }
	})

	amp.on('agent.end', async (event, ctx) => {
		if (turns.get(event.thread.id)?.id === String(event.id)) turns.delete(event.thread.id)
		if (event.status === 'error') return
		const root = ctx.system.workspaceRoot ? amp.helpers.filePathFromURI(ctx.system.workspaceRoot) : '.'
		const script = RUN_PY.startsWith('/') ? RUN_PY : `${root}/${RUN_PY}`
		const guard = script.replace(/scripts\/run\.py$/, 'assets/hooks/diagnostics.py')
		const mode = event.status === 'cancelled' || pause.test(event.message) ? 'pause' : 'watchdog'
		try {
			const result = await ctx.$`python3 -B ${guard} ${script} ${root} ${event.thread.id} Amp ${mode} ${HOOK_PROTOCOL}`
			if (result.exitCode !== 0) {
				await ctx.ui?.notify(manual)
				return
			}
			if (mode === 'pause' || !result.stdout.trim()) return
			const recovery: unknown = JSON.parse(result.stdout)
			if (!recovery || typeof recovery !== 'object' || !('message' in recovery) || !('limit' in recovery)) return
			const { message, limit } = recovery
			if (typeof message !== 'string' || typeof limit !== 'number' || !Number.isSafeInteger(limit) || limit < 1) return
			if (!('progress' in recovery)) {
				if (event.message.startsWith(message) || event.message.startsWith(marker)) return
				return { action: 'continue', userMessage: message, maxContinuations: limit }
			}
			const { progress } = recovery
			if (typeof progress !== 'string' || !progress) return
			let total = 0
			let streak = 0
			if (event.message.startsWith(marker)) {
				const previous: unknown = JSON.parse(event.message.slice(marker.length).split('\n', 1)[0])
				if (!Array.isArray(previous)) return
				const [last, count, chain] = previous
				if (typeof last !== 'string' || !Number.isSafeInteger(count) || !Number.isSafeInteger(chain) || count < 1 || chain < count) return
				total = chain
				if (last === progress) streak = count
			}
			// Amp counts the whole chain, including recoveries before the last progress change.
			const maxContinuations = total - streak + limit
			if (streak >= limit || !Number.isSafeInteger(maxContinuations)) return
			const userMessage = `${marker}${JSON.stringify([progress, streak + 1, total + 1])}\n${message}`
			return { action: 'continue', userMessage, maxContinuations }
		} catch {
			await ctx.ui?.notify(manual)
			return
		}
	})
}
