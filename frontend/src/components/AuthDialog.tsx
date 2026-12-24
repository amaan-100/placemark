import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { Loader2, X } from "lucide-react";
import { api } from "../api/client";
import { authClient, getAccessToken } from "../lib/auth";
import { Btn, EASE } from "./ui";

type Mode = "signIn" | "signUp";

/**
 * Does this browser hold work saved without an account?
 *
 * The resume, applications and interviews all live in the anonymous session,
 * so the server's own counters answer it. A failure reads as "nothing to
 * warn about" rather than blocking sign-in.
 */
async function hasAnonymousWork(): Promise<boolean> {
  try {
    const [dashboard, resume] = await Promise.all([
      api.getDashboard().catch(() => null),
      api
        .getLatestResume()
        .then(() => true)
        .catch(() => false),
    ]);
    return Boolean(
      resume ||
        (dashboard &&
          (dashboard.applications > 0 || dashboard.interviews > 0)),
    );
  } catch {
    return false;
  }
}

export function AuthDialog({
  open,
  onClose,
  onSignedIn,
}: {
  open: boolean;
  onClose: () => void;
  onSignedIn: () => void;
}) {
  const [mode, setMode] = useState<Mode>("signIn");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Work done in this browser without an account. If there is any, a sign-in
  // switches to the account's workspace and that work stays behind, so the
  // student is told before the switch happens.
  const [anonymousWork, setAnonymousWork] = useState(false);
  const [confirmSwitch, setConfirmSwitch] = useState(false);
  const workCheckRef = useRef<Promise<boolean> | null>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const reduce = useReducedMotion();
  // Read through refs so the effects below do not re-run (and clear the typed
  // password) when a prop or `busy` changes identity — only when the dialog
  // opens or closes.
  const busyRef = useRef(busy);
  busyRef.current = busy;
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (open) {
      setError(null);
      setPassword("");
    }
  }, [open]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const previous = document.activeElement as HTMLElement | null;
    const timer = window.setTimeout(() => panelRef.current?.focus(), 60);
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busyRef.current) {
        onCloseRef.current();
      }
      if (event.key === "Tab" && panelRef.current) {
        const elements = panelRef.current.querySelectorAll<HTMLElement>(
          'button, input, [href], textarea, [tabindex]:not([tabindex="-1"])',
        );
        const list = Array.from(elements).filter(
          (element) => !element.hasAttribute("disabled"),
        );
        if (!list.length) {
          return;
        }
        const first = list[0];
        const last = list[list.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
      previous?.focus?.();
    };
  }, [open]);

  useEffect(() => {
    if (!open) {
      setConfirmSwitch(false);
      workCheckRef.current = null;
      return undefined;
    }
    let active = true;
    setAnonymousWork(false);
    const check = hasAnonymousWork();
    workCheckRef.current = check;
    void check.then((hasWork) => {
      if (active) {
        setAnonymousWork(hasWork);
      }
    });
    return () => {
      active = false;
    };
  }, [open]);

  useEffect(() => {
    if (!confirmSwitch) {
      return undefined;
    }
    const timer = window.setTimeout(() => panelRef.current?.focus(), 30);
    return () => window.clearTimeout(timer);
  }, [confirmSwitch]);

  if (!authClient) {
    return null;
  }

  const performAuth = async () => {
    if (!authClient) {
      return;
    }
    const cleanEmail = email.trim().toLowerCase();
    setBusy(true);
    setError(null);
    try {
      const result =
        mode === "signUp"
          ? await authClient.signUp.email({
              email: cleanEmail,
              password,
              name: cleanEmail,
            })
          : await authClient.signIn.email({ email: cleanEmail, password });

      if (result?.error) {
        setError(
          result.error.message ?? "That did not work. Check your details.",
        );
        setConfirmSwitch(false);
        return;
      }

      // The auth client can trail the sign-in call by a moment. Do not hand off
      // until a token is actually readable, or the next request goes out
      // anonymous and the UI shows "no account".
      for (let attempt = 0; attempt < 10; attempt += 1) {
        if (await getAccessToken()) {
          break;
        }
        await new Promise((resolve) => setTimeout(resolve, 150));
      }

      onSignedIn();
    } catch (caught) {
      setError(
        caught instanceof Error
          ? caught.message
          : "That did not work. Try again.",
      );
      setConfirmSwitch(false);
    } finally {
      setBusy(false);
    }
  };

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!authClient) {
      return;
    }
    const cleanEmail = email.trim().toLowerCase();
    if (!cleanEmail || !cleanEmail.includes("@")) {
      setError("Enter a valid email address.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }

    // Signing up creates a fresh workspace, so the browser's anonymous work is
    // adopted rather than abandoned. Only signing in to an account that already
    // has a workspace can leave this browser's work behind.
    if (mode === "signIn" && !confirmSwitch) {
      // The check that warmed this state when the dialog opened may not have
      // finished yet (it hit the server); confirm it now rather than guessing.
      let hasWork = anonymousWork;
      if (!hasWork) {
        setBusy(true);
        try {
          const check = workCheckRef.current ?? hasAnonymousWork();
          workCheckRef.current = check;
          hasWork = await check;
        } finally {
          setBusy(false);
        }
      }
      if (hasWork) {
        setAnonymousWork(true);
        setError(null);
        setConfirmSwitch(true);
        return;
      }
    }

    await performAuth();
  };

  return (
    <AnimatePresence>
      {open ? (
        <motion.div
          className="fixed inset-0 z-[80] flex items-end justify-center overflow-y-auto p-0 sm:items-center sm:p-6"
          initial={reduce ? false : { opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={reduce ? undefined : { opacity: 0 }}
          role="dialog"
          aria-modal="true"
          aria-labelledby="auth-title"
        >
          <div
            className="absolute inset-0 bg-ink/60 backdrop-blur-[2px]"
            onClick={() => (!busy ? onClose() : undefined)}
            aria-hidden="true"
          />
          <motion.div
            ref={panelRef}
            tabIndex={-1}
            initial={reduce ? false : { opacity: 0, y: 32, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={reduce ? undefined : { opacity: 0, y: 20, scale: 0.98 }}
            transition={{ duration: 0.35, ease: EASE }}
            className="relative mb-[env(safe-area-inset-bottom)] max-h-[92dvh] w-full max-w-md overflow-y-auto rounded-t-[6px] border-2 border-ink bg-card p-5 shadow-[0_24px_60px_rgba(22,19,14,0.35)] sm:mb-0 sm:rounded-[6px] sm:p-8"
          >
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2
                  id="auth-title"
                  className="font-display text-2xl font-semibold"
                >
                  {confirmSwitch
                    ? "Signing in switches workspaces"
                    : mode === "signIn"
                      ? "Sign in"
                      : "Create an account"}
                </h2>
                <p className="mt-1 text-sm text-inksoft">
                  {confirmSwitch
                    ? "Your account has its own workspace."
                    : "Keep this workspace on every device. Your resume, drafts, and practice history follow you."}
                </p>
              </div>
              <button
                onClick={onClose}
                disabled={busy}
                aria-label="Close sign-in dialog"
                className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full border border-line hover:border-ink hover:bg-paper2 disabled:opacity-40"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {confirmSwitch ? (
              <div className="mt-6">
                <p className="text-sm leading-relaxed text-inksoft">
                  This browser has a resume, drafts or practice history saved
                  without an account. Signing in switches to your account&rsquo;s
                  workspace — if that workspace already has data, the work saved
                  in this browser stays behind and will not appear in your
                  account.
                </p>
                <div className="mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
                  <Btn
                    variant="ghost"
                    onClick={() => setConfirmSwitch(false)}
                    disabled={busy}
                  >
                    Stay signed out
                  </Btn>
                  <Btn onClick={() => void performAuth()} disabled={busy}>
                    {busy ? (
                      <Loader2
                        className="h-4 w-4 animate-spin"
                        aria-hidden="true"
                      />
                    ) : null}
                    Sign in and switch
                  </Btn>
                </div>
              </div>
            ) : (
              <>
            <form onSubmit={submit} className="mt-6 space-y-4">
              <div>
                <label htmlFor="auth-email" className="text-sm font-medium">
                  Email
                </label>
                <input
                  id="auth-email"
                  type="email"
                  autoComplete="email"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  disabled={busy}
                  className="mt-2 min-h-[44px] w-full rounded-[3px] border border-linedark bg-paper px-3 text-sm focus:border-accent"
                />
              </div>
              <div>
                <label htmlFor="auth-password" className="text-sm font-medium">
                  Password
                </label>
                <input
                  id="auth-password"
                  type="password"
                  autoComplete={
                    mode === "signUp" ? "new-password" : "current-password"
                  }
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  disabled={busy}
                  className="mt-2 min-h-[44px] w-full rounded-[3px] border border-linedark bg-paper px-3 text-sm focus:border-accent"
                />
                {mode === "signUp" ? (
                  <p className="mt-1.5 text-xs text-inksoft">
                    At least 8 characters.
                  </p>
                ) : null}
              </div>

              {error ? (
                <p
                  className="rounded-[4px] border border-err/40 bg-errbg px-3 py-2 text-sm text-err"
                  role="alert"
                >
                  {error}
                </p>
              ) : null}

              <Btn type="submit" disabled={busy} className="w-full">
                {busy ? (
                  <Loader2
                    className="h-4 w-4 animate-spin"
                    aria-hidden="true"
                  />
                ) : null}
                {mode === "signIn" ? "Sign in" : "Create account"}
              </Btn>
            </form>

            <p className="mt-4 text-center text-sm text-inksoft">
              {mode === "signIn"
                ? "No account yet?"
                : "Already have an account?"}{" "}
              <button
                type="button"
                onClick={() => {
                  setMode(mode === "signIn" ? "signUp" : "signIn");
                  setError(null);
                }}
                className="font-medium text-accentdark underline underline-offset-2"
              >
                {mode === "signIn" ? "Create one" : "Sign in"}
              </button>
            </p>
              </>
            )}
          </motion.div>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}
