// Before each turn, asks the orchestrating-work recorder whether this thread is a lead, idle or not, and
// appends its pointer, or a recovery fault, to the turn, so a lead whose context was compacted finds its
// role again. After each normal turn it asks whether the lead stopped with actionable work and, if so,
// continues it once. A pause request or a cancelled turn suspends that recovery. The policy lives in
// `run.py leads`; this file only calls it and passes its output on.
import type { PluginAPI } from '@ampcode/plugin'

export const description = 'Restore orchestration context and resume opted-in runs that stop with actionable work.'

// Where run.py is: relative to the repository root, or absolute. Set it when you install this file. Use a path with
// no version in it: a pinned path stops existing when the skill updates, and the hook then adds nothing.
const RUN_PY = 'skills/scoussens-skills/orchestrating-work/scripts/run.py'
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
			const { message: userMessage, limit: maxContinuations } = recovery
			if (typeof userMessage !== 'string' || typeof maxContinuations !== 'number' || !Number.isSafeInteger(maxContinuations) || maxContinuations < 1) return
			// Routine inspections change tokens without changing the reason for recovery.
			if (event.message.startsWith(userMessage)) return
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
