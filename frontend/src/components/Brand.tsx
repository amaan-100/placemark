import mark from '../lib/mark.json';
import { cn } from '../utils/cn';

/**
 * The Placemark mark.
 *
 * Four corner brackets framing one solid square: registration marks around
 * the thing that matters. "Placemark" is a printer's and a cartographer's word
 * for exactly this — a mark that fixes a position — and "placement" is the
 * job it is here to help with. The brackets take the surrounding text colour
 * so the mark works on paper and on the ink tile alike; the square is always
 * the vermilion accent, because it is the one thing being pointed at.
 *
 * The geometry lives in `src/lib/mark.json` so the header, the favicon and
 * the generated image assets can never drift apart.
 */
export const MARK = mark;

export function BrandMark({
  className,
  size = 24,
  accent = MARK.accent,
  title,
}: {
  className?: string;
  size?: number;
  accent?: string;
  /** Give the mark an accessible name when it stands alone. */
  title?: string;
}) {
  return (
    <svg
      viewBox={MARK.viewBox}
      width={size}
      height={size}
      fill="none"
      className={cn('shrink-0', className)}
      role={title ? 'img' : undefined}
      aria-hidden={title ? undefined : true}
      aria-label={title}
    >
      {title ? <title>{title}</title> : null}
      <path
        d={MARK.path}
        stroke="currentColor"
        strokeWidth={MARK.strokeWidth}
        strokeLinecap="square"
      />
      <rect
        x={MARK.square.x}
        y={MARK.square.y}
        width={MARK.square.size}
        height={MARK.square.size}
        fill={accent}
      />
    </svg>
  );
}

/**
 * The mark on its ink tile, beside the wordmark. Used in both headers so the
 * two never disagree about what the product looks like.
 */
export function BrandLockup({
  className,
  markClassName,
  size = 36,
}: {
  className?: string;
  markClassName?: string;
  size?: number;
}) {
  return (
    <span className={cn('flex items-center gap-3', className)}>
      <span
        className="flex shrink-0 items-center justify-center rounded-[3px] bg-ink text-paper"
        style={{ width: size, height: size }}
      >
        <BrandMark size={Math.round(size * MARK.tileRatio)} className={markClassName} />
      </span>
      <span className="font-display text-lg font-bold tracking-tight">Placemark</span>
    </span>
  );
}
