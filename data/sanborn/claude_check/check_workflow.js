export const meta = {
  name: 'sanborn-claude-check',
  description: 'Check Sanborn 1922 plates by eye in two halves, then an independent reviewer finds clear errors and a fixer corrects them',
  phases: [{ title: 'Check' }, { title: 'Verify' }, { title: 'Fix' }],
}
const ROOT = 'C:\\Users\\peckb\\Documents\\_Personal\\_Cincinnati Rail\\3D'
const CHECK = { type: 'object', properties: { wrong: { type: 'integer' }, added: { type: 'integer' }, doubts: { type: 'array', items: { type: 'string' } }, systematic: { type: 'array', items: { type: 'string' } } }, required: ['wrong', 'added', 'doubts'] }
const PROBS = { type: 'object', properties: { tiles_looked: { type: 'integer' }, problems: { type: 'array', items: { type: 'object', properties: { tile: { type: 'string' }, x: { type: 'number' }, y: { type: 'number' }, kind: { type: 'string', enum: ['wrong_line', 'missing_side', 'corner', 'other'] }, note: { type: 'string' } }, required: ['tile', 'kind', 'note'] } } }, required: ['tiles_looked', 'problems'] }
const FIX = { type: 'object', properties: { fixed: { type: 'integer' }, not_fixed: { type: 'array', items: { type: 'string' } }, removed_adds: { type: 'integer' }, counts: { type: 'string' } }, required: ['fixed', 'not_fixed', 'counts'] }

const checkPrompt = (p, part, c0, c1, o0, o1) => `Read data/sanborn/claude_check/BRIEF.md (repo root: ${ROOT}) and follow it for plate N = ${p.n}, part name "${part}": your tiles are every row 0-${p.rows - 1} in columns ${c0}-${c1} (r0_c${c0} ... r${p.rows - 1}_c${c1}). The tiles are already rendered. Write N/verdicts_${part}.json, and pass \`--tiles\` with your tiles to apply.py. Another checker does columns ${o0}-${o1} at the same time with its own file. Tiles that are only margin or blank paper need no work. Keep helper scripts in your own scratch subfolder (N/scratch_${part}/). Return: how many found lines you marked wrong, how many sides you added, your doubts for Ben (tile + what, short), and systematic faults of the found lines.`

const verifyPrompt = (p) => `Plate ${p.n} of the 1922 Sanborn set (repo root ${ROOT}). Read data/sanborn/claude_check/BRIEF.md for what counts as a block side (its conventions) and its rules. You are not a checker: you are an independent reviewer of a finished check. Checkers wrote data/sanborn/claude_check/${p.n}/verdicts_*.json and apply.py made ${p.n}/edges_claude.json.
Step 1: from data/sanborn/claude_check run \`python apply.py ${p.n} --review\` once (all verdict files, whole plate) so the review tiles in ${p.n}/review/ are current.
Step 2: look at every review tile with map content (skip margin and blank paper), zooming into the scan where needed, and list only CLEAR errors:
- wrong_line: a final line on something that is not a block side (rail track, pipe or sewer line, a thin building/frontage/dimension line inside the heavy block line, bridge or viaduct deck edge, lettering, a colour band);
- missing_side: a heavy block side (street or alley side, the outer heavy line of a block) with no final line along a real stretch (more than about 40 px);
- corner: two sides that should meet but stop short, or run past each other.
Give the tile name and tile px for each. When unsure, leave it out: a short list of sure errors beats a long list of guesses.
Write nothing except scratch files in ${p.n}/verify_scratch/. Never read or write edges_ben.json or rail_ben.json, no GPU, don't run score.py or diff.py.`

const fixPrompt = (p, probs) => `Plate ${p.n} of the 1922 Sanborn set (repo root ${ROOT}). Read data/sanborn/claude_check/BRIEF.md and follow its rules and conventions. An independent reviewer found these problems in the finished check of plate ${p.n} (tile names and tile px refer to ${p.n}/review/ tiles; ${p.n}/tiles/ has the same grid with the found-line numbering):
${JSON.stringify(probs, null, 1)}
For each one, look at the scan and tiles yourself and fix only those you agree with:
- a wrong found line kept: mark its found-line id (numbering in ${p.n}/tiles/ and ${p.n}/lines.json) wrong in ${p.n}/verdicts_fix.json (BRIEF format);
- a missing side: an add in tile px in ${p.n}/verdicts_fix.json;
- a wrong line that came from a checker's add in ${p.n}/verdicts_west.json or verdicts_east.json: delete that one add entry from that file and touch nothing else in it.
Then run \`python apply.py ${p.n} --review\` once and look at the tiles you changed. One round only. Scratch files go in ${p.n}/fix_scratch/. Return how many you fixed, the ones you did not fix (with why, short), how many checker adds you removed, and apply.py's printed counts.`

const results = await pipeline(args,
  async (p) => {
    if (!p.check) return { skipped: true }
    const w = Math.floor((p.cols + 1) / 2)
    const [west, east] = await parallel([
      () => agent(checkPrompt(p, 'west', 0, w - 1, w, p.cols - 1), { label: `check ${p.n} west`, phase: 'Check', schema: CHECK, agentType: 'general-purpose' }),
      () => agent(checkPrompt(p, 'east', w, p.cols - 1, 0, w - 1), { label: `check ${p.n} east`, phase: 'Check', schema: CHECK, agentType: 'general-purpose' }),
    ])
    if (!west || !east) throw new Error(`plate ${p.n}: a checker failed`)
    return { west, east }
  },
  async (chk, p) => {
    const v = await agent(verifyPrompt(p), { label: `verify ${p.n}`, phase: 'Verify', schema: PROBS, agentType: 'general-purpose' })
    return { chk, v }
  },
  async (r, p) => {
    const probs = (r.v && r.v.problems) || []
    if (!probs.length) { log(`plate ${p.n}: reviewer found no clear errors`); return { n: p.n, ...r, fix: null } }
    const fix = await agent(fixPrompt(p, probs), { label: `fix ${p.n}`, phase: 'Fix', schema: FIX, agentType: 'general-purpose' })
    log(`plate ${p.n}: ${probs.length} problems, fixed ${fix ? fix.fixed : '?'}`)
    return { n: p.n, ...r, fix }
  })
return results
