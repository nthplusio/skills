// Before each turn, asks the orchestrating-work recorder which unsettled runs this thread leads and
// appends its pointer to the turn, so a lead whose context was compacted finds its run again. The
// policy lives in `run.py leads`; this file only calls it and passes its output on.
import type { PluginAPI } from '@ampcode/plugin'

// Where run.py is: relative to the repository root, or absolute. Set it when you install this file.
const RUN_PY = 'skills/scoussens-skills/orchestrating-work/scripts/run.py'

export default function (amp: PluginAPI) {
	amp.on('agent.start', async (event, ctx) => {
		const root = ctx.system.workspaceRoot ? amp.helpers.filePathFromURI(ctx.system.workspaceRoot) : '.'
		const script = RUN_PY.startsWith('/') ? RUN_PY : `${root}/${RUN_PY}`
		try {
			const result = await ctx.$`python3 -B ${script} leads --root ${root} --handle ${event.thread.id}`
			const text = result.exitCode === 0 ? result.stdout.trim() : ''
			if (text) return { message: { content: text, display: false } }
		} catch {
			// The pointer helps; it never gates a turn.
		}
		return
	})
}
