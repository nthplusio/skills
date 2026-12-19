// Before each turn, asks the orchestrating-work recorder whether this thread is a lead, idle or not, and
// appends its pointer, or a recovery fault, to the turn, so a lead whose context was compacted finds its
// role again. The policy lives in `run.py leads`; this file only calls it and passes its output on.
import type { PluginAPI } from '@ampcode/plugin'

// Where run.py is: relative to the repository root, or absolute. Set it when you install this file.
const RUN_PY = 'skills/scoussens-skills/orchestrating-work/scripts/run.py'

export default function (amp: PluginAPI) {
	amp.on('agent.start', async (event, ctx) => {
		const root = ctx.system.workspaceRoot ? amp.helpers.filePathFromURI(ctx.system.workspaceRoot) : '.'
		const script = RUN_PY.startsWith('/') ? RUN_PY : `${root}/${RUN_PY}`
		try {
			const result = await ctx.$`python3 -B ${script} leads --root ${root} --handle ${event.thread.id} --hook Amp`
			const text = result.exitCode === 0 ? result.stdout.trim() : fault(script, `it exited ${result.exitCode}`)
			if (text) return { message: { content: text, display: false } }
		} catch (err) {
			// The pointer helps; it never gates a turn.
			return { message: { content: fault(script, String(err)), display: false } }
		}
		return
	})
}

function fault(script: string, why: string) {
	return `Orchestrating-work recovery fault: the resume hook could not run ${script} (${why}). If you lead ` +
		'orchestrated work, find the installed orchestrating-work skill and run its scripts/run.py resume.'
}
