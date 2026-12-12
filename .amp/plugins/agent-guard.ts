// Runs scripts/agent-guard.py before each tool call. The policy lives in that
// script; this file only passes the call to it and turns exit 2 into a rejection.
import type { PluginAPI } from '@ampcode/plugin'

export default function (amp: PluginAPI) {
	amp.on('tool.call', async (event, ctx) => {
		const root = ctx.system.workspaceRoot ? amp.helpers.filePathFromURI(ctx.system.workspaceRoot) : '.'
		const shell = amp.helpers.shellCommandFromToolCall(event)
		const input = event.input as Record<string, unknown>
		const cwd = shell?.dir ?? (typeof input.workdir === 'string' ? input.workdir : root)
		// Send only what the guard reads: file contents in edit calls can exceed the argv size limit,
		// and a failed spawn would let the call through.
		const paths = Object.fromEntries(
			['file_path', 'path', 'filePath', 'notebook_path', 'target_file', 'absolute_path', 'glob']
				.filter((key) => typeof input[key] === 'string')
				.map((key) => [key, input[key]]),
		)
		const payload = JSON.stringify({ command: shell?.command, cwd, tool_input: paths })
		const result = await ctx.$`python3 ${root}/scripts/agent-guard.py --json ${payload}`
		return result.exitCode === 2
			? { action: 'reject-and-continue', message: result.stderr.trim() }
			: { action: 'allow' }
	})
}
