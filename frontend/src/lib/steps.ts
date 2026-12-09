import type { AgentId } from './agents';

export type Step = 1 | 2 | 3 | 4;

export const STEPS: {
  n: Step;
  name: string;
  agent: AgentId;
  agentName: string;
  blurb: string;
}[] = [
  {
    n: 1,
    name: 'Profile',
    agent: 'resume',
    agentName: 'Resume Agent',
    blurb:
      'Resume Agent extracts skills, a summary, and the grounded facts later steps may use.',
  },
  {
    n: 2,
    name: 'Matches',
    agent: 'job',
    agentName: 'Job Agent',
    blurb:
      'Job Agent searches live listings and ranks them against your resume.',
  },
  {
    n:  3,
    name: 'Approve',
    agent: 'document',
    agentName: 'Document Agent + Application Agent',
    blurb:
      'Document Agent drafts, Application Agent gates — you review, edit, and approve before anything moves.',
  },
  {
    n: 4,
    name: 'Practice',
    agent: 'interview',
    agentName: 'Interview Agent',
    blurb:
      'Interview Agent asks one question at a time and scores each answer against a rubric.',
  },
];
