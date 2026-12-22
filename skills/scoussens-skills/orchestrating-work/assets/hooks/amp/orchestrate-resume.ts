// Before each turn, asks the orchestrating-work recorder whether this thread is a lead, idle or not, and
// appends its pointer, or a recovery fault, to the turn, so a lead whose context was compacted finds its
// role again. After each normal turn it asks whether the lead stopped with actionable work and, if so,
// counts consecutive recoveries at the same progress point. A pause request or a cancelled turn suspends recovery.
import type { PluginAPI } from '@ampcode/plugin'

export const description = 'Restore orchestration context and resume opted-in runs that stop with actionable work.'

// Set this to the installed skill's scripts/run.py, relative to the repository root or absolute.
const RUN_PY = 'skills/scoussens-skills/orchestrating-work/scripts/run.py'
const HOOK_PROTOCOL = 2
const manual = 'Orchestrating-work recovery fault: manual-only recovery. Check the installed hook and diagnostic storage, then run resume. Do not retry automatically.'
const marker = '[orchestrating-work:watchdog] '
const pause = /^\s*(?:please\s+)?(?:pause|stop|cancel)(?:\s+(?:this|the))?(?:\s+(?:run|orchestration|watchdog))?(?:[.,!]|\s*$)/i

export default function (amp: PluginAPI) {
	amp.on('agent.start', async (event, ctx) => {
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
			if (!pointer) return
			// A relay can have the same words. Only the recorder's export lookup can establish authority.
			const hint = /^(?:Cancel goal|Allow|Deny|Revoke) /.test(event.message)
				? `\nCheck the owner's original with python3 -B ${script.replace(/run\.py$/, 'intake.py')} amp-sources <workspace>. Use its ID and author, never a relay.`
				: ''
			return { message: { content: pointer + hint, display: false } }
		} catch {
			return { message: { content: manual, display: true } }
		}
	})

	amp.on('agent.end', async (event, ctx) => {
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
