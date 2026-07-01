/**
 * Client-side mirror of the crisis short-circuit that the LLM gateway
 * (llm/safety.py) enforces server-side. This is a UX guard so the chat surface
 * can show the crisis-safety card immediately and skip any model call; the
 * authoritative gate still lives on the backend. Conservative keyword match.
 */

const CRISIS_PATTERNS: RegExp[] = [
  /\bkill (myself|me)\b/i,
  /\bend (my|it all) life\b/i,
  /\bend my life\b/i,
  /\b(want|going) to die\b/i,
  /\bsuicid(e|al)\b/i,
  /\bself[-\s]?harm\b/i,
  /\bhurt myself\b/i,
  /\bno reason to live\b/i,
  /\boverdose\b/i,
];

export function crisisShortCircuit(text: string): boolean {
  return CRISIS_PATTERNS.some((re) => re.test(text));
}
