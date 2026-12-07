/**
 * Rewrite cross-repo GitHub references in issue and PR bodies before gh posts.
 *
 * A github.com issue/PR URL in another repo, or a bare owner/repo#N, creates a
 * public cross-reference event; the repo convention is redirect.github.com.
 * verify.py covers files, this covers what the agent writes to GitHub.
 */

import { readFileSync, writeFileSync } from "node:fs";
import type { HookAPI } from "@oh-my-pi/pi-coding-agent/extensibility/hooks";

const SELF = ["tscibilia", "home-ops"];
const URL_RE =
  /https?:\/\/(?:www\.)?github\.com\/([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+)\/(issues|pull|discussions)\/(\d+)/g;
const BARE_RE = /(?<!\[)\b([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+)#(\d+)\b(?!\])/g;
const POSTS = /\bgh\s+(?:issue|pr)\s+(?:create|comment|edit)\b/;
const API_BODY = /\bgh\s+api\b[\s\S]*(?:--raw-field|--field|-f|-F)\s+body=/;
const BODY_FILE = /(?:--body-file[= ]|(?:-F|--field)[= ]body=@)(\S+)/g;

function rewrite(text: string): string {
  return text
    .replace(URL_RE, (match, owner, repo, kind, n) =>
      owner === SELF[0] && repo === SELF[1]
        ? match
        : `https://redirect.github.com/${owner}/${repo}/${kind}/${n}`,
    )
    .replace(
      BARE_RE,
      (_, owner, repo, n) =>
        `[${owner}/${repo}#${n}](https://redirect.github.com/${owner}/${repo}/issues/${n})`,
    );
}

export default function hook(pi: HookAPI): void {
  pi.on("tool_call", async (event) => {
    if (event.toolName !== "bash") return;
    const command = String(event.input.command ?? "");
    if (!POSTS.test(command) && !API_BODY.test(command)) return;

    for (const match of command.matchAll(BODY_FILE)) {
      try {
        const body = readFileSync(match[1], "utf8");
        const next = rewrite(body);
        if (next !== body) writeFileSync(match[1], next);
      } catch {
        // A missing file is gh's error to report.
      }
    }

    const next = rewrite(command);
    if (next === command) return;
    return { input: { ...event.input, command: next } };
  });
}
