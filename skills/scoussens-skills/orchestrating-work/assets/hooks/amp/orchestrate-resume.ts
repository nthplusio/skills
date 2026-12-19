// Before each turn, asks the orchestrating-work recorder whether this thread is a lead, idle or not, and
// appends its pointer, or a recovery fault, to the turn, so a lead whose context was compacted finds its
// role again. After each normal turn it asks whether the lead stopped with actionable work and, if so,
// counts consecutive recoveries at the same progress point. A pause request or a cancelled turn suspends recovery.
import type { PluginAPI } from '@ampcode/plugin'

export const description = 'Restore orchestration context and resume opted-in runs that stop with actionable work.'

// Where run.py is: relative to the repository root, or absolute. Set it when you install this file. Use a path with
// no version in it: a pinned path stops existing when the skill updates, and the hook then adds nothing.
const RUN_PY = 'skills/scoussens-skills/orchestrating-work/scripts/run.py'
const marker = '[orchestrating-work:watchdog] '
const pause = /^\s*(?:please\s+)?(?:pause|stop|cancel)(?:\s+(?:this|the))?(?:\s+(?:run|orchestration|watchdog))?(?:[.,!]|\s*$)/i

export default function (amp: PluginAPI) {
	amp.on('agent.start', async (event, ctx) => {
		const root = ctx.system.workspaceRoot ? amp.helpers.filePathFromURI(ctx.system.workspaceRoot) : '.'
		const script = RUN_PY.startsWith('/') ? RUN_PY : `${root}/${RUN_PY}`
		try {
			if (pause.test(event.message)) {
				await ctx.$`python3 -B ${script} leads --root ${root} --handle ${event.thread.id} --pause-watchdog`
				return
			}
			const result = await ctx.$`python3 -B ${script} leads --root ${root} --handle ${event.thread.id} --hook Amp`
			const text = result.exitCode === 0 ? result.stdout.trim() : fault(script, `it exited ${result.exitCode}`)
			if (text) return { message: { content: text, display: false } }
		} catch (err) {
			// The pointer helps; it never gates a turn.
			return { message: { content: fault(script, String(err)), display: false } }
		}
		return
	})

	amp.on('agent.end', async (event, ctx) => {
		if (event.status === 'error') return
		const root = ctx.system.workspaceRoot ? amp.helpers.filePathFromURI(ctx.system.workspaceRoot) : '.'
		const script = RUN_PY.startsWith('/') ? RUN_PY : `${root}/${RUN_PY}`
		try {
			if (event.status === 'cancelled' || pause.test(event.message)) {
				await ctx.$`python3 -B ${script} leads --root ${root} --handle ${event.thread.id} --pause-watchdog`
				return
			}
			const result = await ctx.$`python3 -B ${script} leads --root ${root} --handle ${event.thread.id} --watchdog`
			if (result.exitCode !== 0 || !result.stdout.trim()) return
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
			// Without a recorder verdict there is no authority to restart.
			return
		}
	})
}

function fault(script: string, why: string) {
	return `Orchestrating-work recovery fault: the resume hook could not run ${script} (${why}). If you lead ` +
		'orchestrated work, find the installed orchestrating-work skill and run its scripts/run.py resume.'
}
