export function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return 'recently';
  }
  return new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: 'numeric',
  }).format(date);
}

export function formatLatency(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) {
    return '—';
  }
  const seconds = ms / 1000;
  if (seconds < 0.1) {
    return '0.1s';
  }
  if (seconds < 10) {
    return `${seconds.toFixed(1)}s`;
  }
  return `${Math.round(seconds)}s`;
}

function summarizeOutput(output: Record<string, unknown>): string {
  const entries = Object.entries(output)
    .filter(([, value]) => value !== null && typeof value !== 'object')
    .slice(0, 3);
  if (entries.length === 0) {
    return 'Run recorded';
  }
  return entries.map(([key, value]) => `${key}: ${String(value)}`).join(' · ');
}

export function summarizeTrace(
  output: Record<string, unknown>,
  traceAction?: string,
): string {
  const action = traceAction || String(output.action ?? '');
  const query = String(output.query ?? '');
  const source = String(output.source ?? '');
  const cached = output.cached === true;
  const count = typeof output.count === 'number' ? output.count : undefined;
  const skills = output.skills as string[] | undefined;
  const llmUsed = (output.llm as { used?: boolean } | undefined)?.used;

  if (action === 'search') {
    const parts: string[] = [];
    parts.push(`Found ${count ?? 0} jobs`);
    if (query) {
      parts.push(`for “${query}”`);
    }
    if (source) {
      parts.push(`— ${source.replaceAll('_', ' ')}`);
    }
    if (cached) {
      parts.push('(cached)');
    }
    return parts.join(' ');
  }
  if (action === 'draft') {
    const skillList = skills ? ` — matched skills: ${skills.slice(0, 4).join(', ')}` : '';
    return `Drafted application${skillList}`;
  }
  if (action === 'analyze') {
    const skillList = skills ? ` — ${skills.length} skills detected` : '';
    return `Analyzed resume${skillList}`;
  }
  if (action === 'evaluate') {
    const score = typeof output.score === 'number' ? output.score : undefined;
    return `Scored interview answer${score !== undefined ? ` — ${score}/100` : ''}`;
  }
  if (action === 'question' || action === 'start') {
    const goal = String(output.goal ?? '');
    return goal ? `Generated interview question - ${goal}` : 'Generated interview question';
  }
  if (action === 'export_ics') {
    const deadline = String(output.deadline ?? '');
    return deadline ? `Exported deadline ${deadline} with 3-day and 1-day alarms` : 'Exported deadline';
  }
  if (llmUsed !== undefined) {
    return `${action} (${llmUsed ? 'AI-assisted' : 'template fallback'})`;
  }
  return summarizeOutput(output);
}

const SOURCE_NAMES: Record<string, string> = {
  live_api: 'Live jobs API',
  mock_fallback: 'Mock fallback',
  greenhouse: 'Greenhouse',
  lever: 'Lever',
  ashby: 'Ashby',
  amazon: 'Amazon Jobs',
  adzuna: 'Adzuna',
  jooble: 'Jooble',
  jobicy: 'Jobicy',
  remoteok: 'RemoteOK',
  none: 'Live search',
};

export function sourceLabel(source: string): string {
  if (!source) {
    return '';
  }
  return source
    .split('+')
    .map((part) => {
      const key = part.trim();
      return SOURCE_NAMES[key] ?? key.replaceAll('_', ' ');
    })
    .filter(Boolean)
    .join(' + ');
}

export function postedAgo(value: string | null): string {
  if (!value) {
    return '';
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return '';
  }
  const hours = Math.floor((Date.now() - date.getTime()) / 3_600_000);
  if (hours < 1) {
    return 'just now';
  }
  if (hours < 24) {
    return `${hours}h ago`;
  }
  const days = Math.floor(hours / 24);
  if (days < 30) {
    return `${days}d ago`;
  }
  const months = Math.floor(days / 30);
  return `${months}mo ago`;
}

const HIDDEN_LABELS: Record<string, string> = {
  seniority: 'senior or leadership',
  role: 'off-role',
  location: 'outside your location',
  stale: 'older than 45 days',
};

export function hiddenSummary(hidden: Record<string, number>): string {
  return Object.entries(hidden ?? {})
    .filter(([, count]) => count > 0)
    .map(([key, count]) => `${count} ${HIDDEN_LABELS[key] ?? key}`)
    .join(' · ');
}

export function statusLabel(status: string): string {
  if (status === 'PENDING_APPROVAL') {
    return 'Pending approval';
  }
  if (status === 'APPROVED') {
    return 'Approved';
  }
  if (status === 'APPLIED') {
    return 'Applied';
  }
  return status.toLowerCase().replaceAll('_', ' ');
}
