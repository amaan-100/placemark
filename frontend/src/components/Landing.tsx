import {
  ArrowRight,
  Check,
  ChevronRight,
  ShieldCheck,
} from "lucide-react";
import { useState } from "react";
import { Btn, Mono, Reveal, ScoreBar } from "./ui";
import { AuthDialog } from "./AuthDialog";
import { BrandLockup } from "./Brand";
import { STEPS } from "../lib/steps";
import { AGENT_META } from "../lib/agents";

export function Landing({ onEnter }: { onEnter: () => void }) {
  const [authOpen, setAuthOpen] = useState(false);
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-40 border-b border-line bg-paper/90 backdrop-blur-sm">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-10">
          <BrandLockup />
          <div className="flex items-center gap-4 sm:gap-5">
            <button
              onClick={() => setAuthOpen(true)}
              className="min-h-[44px] text-sm font-medium text-inksoft underline-offset-4 hover:text-ink hover:underline"
            >
              Sign in
            </button>
            <Btn onClick={onEnter} className="hidden sm:inline-flex">
              Open the workspace <ArrowRight className="h-4 w-4" />
            </Btn>
          </div>
        </div>
      </header>

      <section className="mx-auto max-w-7xl px-4 pb-16 pt-14 sm:px-6 lg:px-10 lg:pt-20">
        <div className="grid items-start gap-12 lg:grid-cols-12">
          <div className="lg:col-span-6">
            <Reveal>
              <h1 className="font-display text-[13vw] font-semibold leading-[0.95] tracking-[-0.02em] sm:text-6xl lg:text-[4.6rem]">
                Your placement,
                <br />
                in four
                <br />
                <span className="text-accent">deliberate</span> steps.
              </h1>
            </Reveal>
            <Reveal delay={0.08}>
              <p className="mt-6 max-w-lg text-lg leading-relaxed text-inksoft">
                Upload your resume. Agents search the listings, draft the
                application and drill you on the role — and nothing moves
                forward without your explicit approval. You see every step they
                took, and how long it took.
              </p>
            </Reveal>
            <Reveal delay={0.16}>
              <div className="mt-8">
                <Btn onClick={onEnter} className="min-h-[52px] px-7 text-base">
                  Start with your resume <ArrowRight className="h-5 w-5" />
                </Btn>
              </div>
            </Reveal>
          </div>

          <div className="lg:col-span-6">
            <Reveal delay={0.2}>
              <div className="relative">
                <div
                  className="absolute -left-3 -top-3 hidden h-full w-full rounded-[6px] border border-linedark sm:block"
                  aria-hidden="true"
                />
                <div className="relative overflow-hidden rounded-[6px] border-2 border-ink bg-card shadow-[8px_8px_0_#16130E]">
                  <div className="flex items-center justify-between border-b-2 border-ink bg-paper2 px-5 py-3">
                    <Mono className="font-semibold">Example session</Mono>
                  </div>
                  <div className="grid sm:grid-cols-5">
                    <div className="border-b border-line p-5 sm:col-span-3 sm:border-b-0 sm:border-r">
                      <p className="font-display text-xl font-semibold leading-snug">
                        Frontend Engineer — Graduate Track
                      </p>
                      <p className="text-sm text-inksoft">
                        Northwind Labs · Bengaluru · Hybrid
                      </p>
                      <div className="mt-4 space-y-2">
                        {[
                          "React + TypeScript match",
                          "Figma-to-code workflow matches",
                          "Final-year eligible",
                        ].map((signal) => (
                          <p
                            key={signal}
                            className="flex items-center gap-2 text-[13px]"
                          >
                            <Check
                              className="h-4 w-4 shrink-0 text-moss"
                              aria-hidden="true"
                            />{" "}
                            {signal}
                          </p>
                        ))}
                      </div>
                      <div className="mt-5 flex items-center justify-between border-t border-line pt-4">
                        <ScoreBar score={92} />
                        <Mono className="text-inksoft">Ranked 1 of 5</Mono>
                      </div>
                    </div>
                    <div className="p-5 sm:col-span-2">
                      <ol className="relative mt-1 space-y-3 border-l border-line pl-4">
                        {[
                          {
                            agent: "resume" as const,
                            label: "Extracted 10 skills from resume",
                            ms: "0.8s",
                          },
                          {
                            agent: "job" as const,
                            label: "Ranked 5 listings against profile",
                            ms: "1.2s",
                          },
                          {
                            agent: "document" as const,
                            label: "Drafted cover note — pending",
                            ms: "1.5s",
                          },
                        ].map(({ agent, label, ms }) => (
                          <li key={label} className="relative">
                            <span
                              className="absolute -left-[21px] top-1 h-2 w-2 rounded-full border-2 bg-card"
                              style={{ borderColor: AGENT_META[agent].color }}
                              aria-hidden="true"
                            />
                            <p className="text-xs font-medium leading-snug">
                              {label}
                            </p>
                            <p className="font-mono text-[11px] text-inksoft tabular-nums">
                              {ms}
                            </p>
                          </li>
                        ))}
                      </ol>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 border-t-2 border-ink bg-ink px-5 py-3 text-paper">
                    <ShieldCheck
                      className="h-4 w-4 shrink-0 text-paper/80"
                      aria-hidden="true"
                    />
                    <Mono>Nothing is auto-submitted</Mono>
                  </div>
                </div>
              </div>
            </Reveal>
          </div>
        </div>
      </section>

      <section
        aria-labelledby="loop-title"
        className="border-t-2 border-ink bg-paper2/60"
      >
        <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-10 lg:py-24">
          <Reveal>
            <h2
              id="loop-title"
              className="font-display text-4xl font-semibold tracking-tight sm:text-5xl"
            >
              The loop, <span className="text-accent">in order.</span>
            </h2>
          </Reveal>
          <ol className="mt-10 divide-y divide-line border-y border-line">
            {STEPS.map((step, index) => (
              <Reveal
                as="li"
                key={step.n}
                delay={index * 0.07}
                className="group grid grid-cols-12 items-baseline gap-3 py-6 transition-colors hover:bg-card/70 sm:gap-6 sm:px-4"
              >
                <span className="col-span-3 font-display text-4xl font-semibold text-accent sm:col-span-1 sm:text-5xl">
                  0{step.n}
                </span>
                <div className="col-span-9 sm:col-span-4">
                  <h3 className="font-display text-2xl font-semibold">
                    {step.name}
                  </h3>
                  <p className="mt-1 text-[13px] text-inksoft">
                    {step.agentName}
                  </p>
                </div>
                <p className="col-span-10 col-start-4 max-w-md text-[15px] leading-relaxed text-inksoft sm:col-span-6 sm:col-start-6">
                  {step.blurb}
                </p>
                <ChevronRight
                  className="col-span-1 hidden h-5 w-5 justify-self-end text-linedark transition-transform group-hover:translate-x-1 group-hover:text-accent sm:block"
                  aria-hidden="true"
                />
              </Reveal>
            ))}
          </ol>
        </div>
      </section>

      <section aria-labelledby="trust-title" className="border-t-2 border-ink">
        <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-10 lg:py-24">
          <Reveal>
            <h2
              id="trust-title"
              className="max-w-2xl text-balance font-display text-4xl font-semibold tracking-tight sm:text-5xl lg:max-w-4xl"
            >
              Trust is the product, <span className="text-accent">not a feature.</span>
            </h2>
          </Reveal>
          <div className="mt-10 grid gap-px overflow-hidden rounded-[6px] border-2 border-ink bg-ink md:grid-cols-3">
            {[
              {
                title: "You stay in control",
                body: "The draft enters a pending state and stops. Approval records your decision and nothing else — no endpoint submits to an employer.",
              },
              {
                title: "Every claim is grounded",
                body: "Agents may only use facts extracted from your resume. A claim that cannot be traced to your document does not get written.",
              },
              {
                title: "Every step is visible",
                body: "Each action is logged as it happens: what the agent did, how long it took, and whether AI was involved.",
              },
            ].map((commitment, index) => (
              <Reveal
                key={commitment.title}
                delay={index * 0.08}
                className="bg-card"
              >
                <div className="flex h-full flex-col p-7">
                  <h3 className="font-display text-2xl font-semibold">
                    {commitment.title}
                  </h3>
                  <p className="mt-3 text-[15px] leading-relaxed text-inksoft">
                    {commitment.body}
                  </p>
                </div>
              </Reveal>
            ))}
          </div>
          <Reveal delay={0.15}>
            <div className="mt-10 flex flex-col items-start justify-between gap-4 rounded-[6px] border border-line bg-card p-7 sm:flex-row sm:items-center">
              <div>
                <p className="font-display text-2xl font-semibold">
                  Ready when you are.
                </p>
                <p className="mt-1 max-w-xl text-sm text-inksoft">
                  No account needed to start. Stay signed out and your resume
                  stays in this browser, deleted after 30 days of inactivity.
                  Sign in to keep it on every device until you delete it.
                </p>
              </div>
              <Btn onClick={onEnter} className="min-h-[52px] px-7">
                Start with your resume <ArrowRight className="h-5 w-5" />
              </Btn>
            </div>
          </Reveal>
        </div>
      </section>

      <footer className="border-t border-line">
        <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-10">
          <Mono className="text-inksoft">Placemark</Mono>
        </div>
      </footer>

      <AuthDialog
        open={authOpen}
        onClose={() => setAuthOpen(false)}
        onSignedIn={() => {
          setAuthOpen(false);
          onEnter();
        }}
      />
    </div>
  );
}
