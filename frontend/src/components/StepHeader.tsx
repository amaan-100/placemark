export function StepHeader({ n, title, sub }: { n: number; title: string; sub: string }) {
  return (
    <header>
      <h2
        id={`s${n}-title`}
        tabIndex={-1}
        className="font-display text-4xl font-semibold tracking-tight sm:text-5xl"
      >
        {title}
      </h2>
      <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-inksoft">{sub}</p>
    </header>
  );
}
