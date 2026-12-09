import { useEffect, useMemo, useState } from "react";

const API_BASE = (import.meta.env.VITE_API_BASE || "http://127.0.0.1:8000").replace(/\/$/, "");
const PHOTO_ROTATE_MS = 8000;
const EMAIL_STORAGE_KEY = "proposalResponderEmail";
const DEDICATION_SONG_SOURCES = [
  { src: "/audio/dedication.m4a", type: "audio/mp4" },
  { src: "/audio/dedication.mp3", type: "audio/mpeg" },
  { src: "/audio/dedication.mp3.mp3", type: "audio/mpeg" },
];
const HUG_IMAGE =
  "https://images.unsplash.com/photo-1516589178581-6cd7833ae3b2?auto=format&fit=crop&w=1200&q=80";

function App() {
  const [responderEmail, setResponderEmail] = useState(() => {
    return window.localStorage.getItem(EMAIL_STORAGE_KEY) || "";
  });
  const [emailLocked, setEmailLocked] = useState(() => Boolean(window.localStorage.getItem(EMAIL_STORAGE_KEY)));
  const [yesLocked, setYesLocked] = useState(false);
  const [proposal, setProposal] = useState(null);
  const [error, setError] = useState("");
  const [currentPhoto, setCurrentPhoto] = useState(0);
  const [isPhotoPaused, setIsPhotoPaused] = useState(false);
  const [isTypingNote, setIsTypingNote] = useState(false);
  const [responseStatus, setResponseStatus] = useState("");
  const [showCelebration, setShowCelebration] = useState(false);
  const [letterOpen, setLetterOpen] = useState(false);
  const [note, setNote] = useState("");
  const [timeButtonShift, setTimeButtonShift] = useState({ x: 0, y: 0 });

  useEffect(() => {
    fetch(`${API_BASE}/api/proposal`)
      .then((res) => {
        if (!res.ok) {
          throw new Error("Could not load proposal details.");
        }
        return res.json();
      })
      .then((data) => {
        setProposal(data);
      })
      .catch((err) => setError(err.message));
  }, []);

  const hearts = useMemo(
    () =>
      new Array(12).fill(0).map((_, index) => ({
        id: index,
        delay: index * 0.6,
        left: 8 + ((index * 7) % 80),
        duration: 7 + (index % 5),
      })),
    []
  );

  const sparkles = useMemo(
    () =>
      new Array(18).fill(0).map((_, index) => ({
        id: index,
        left: 4 + ((index * 11) % 92),
        delay: index * 0.4,
        size: 10 + (index % 4) * 4,
      })),
    []
  );

  useEffect(() => {
    if (!proposal?.photos?.length || isPhotoPaused || isTypingNote) {
      return;
    }

    const timerId = setInterval(() => {
      setCurrentPhoto((prev) => (prev + 1) % proposal.photos.length);
    }, PHOTO_ROTATE_MS);

    return () => clearInterval(timerId);
  }, [proposal, isPhotoPaused, isTypingNote]);

  const goToNextPhoto = () => {
    if (!proposal?.photos?.length) {
      return;
    }
    setCurrentPhoto((prev) => (prev + 1) % proposal.photos.length);
  };

  const goToPreviousPhoto = () => {
    if (!proposal?.photos?.length) {
      return;
    }
    setCurrentPhoto((prev) => (prev - 1 + proposal.photos.length) % proposal.photos.length);
  };

  const dodgeTimeButton = () => {
    const positions = [
      { x: 0, y: 0 },
      { x: -120, y: -38 },
      { x: 110, y: -26 },
      { x: -90, y: 24 },
      { x: 92, y: 30 },
      { x: -42, y: 42 },
      { x: 42, y: -44 },
    ];

    setTimeButtonShift((prev) => {
      let candidate = positions[Math.floor(Math.random() * positions.length)];
      while (candidate.x === prev.x && candidate.y === prev.y) {
        candidate = positions[Math.floor(Math.random() * positions.length)];
      }
      return candidate;
    });
  };

  const onTryNeedTime = (event) => {
    event.preventDefault();
    dodgeTimeButton();
    setResponseStatus("That button is too shy today... maybe try the other one ❤");
  };

  const closeCelebration = () => {
    setShowCelebration(false);
  };

  const changeEmailForTesting = () => {
    const confirmed = window.confirm(
      "Change email? This will reopen the email gate on this browser."
    );
    if (!confirmed) {
      return;
    }

    window.localStorage.removeItem(EMAIL_STORAGE_KEY);
    setEmailLocked(false);
    setYesLocked(false);
    setResponderEmail("");
    setResponseStatus("Email reset. Enter a email to continue.");
    setShowCelebration(false);
  };

  const checkLockStatus = async (proposalId, email) => {
    const query = new URLSearchParams({ proposalId, responderEmail: email });
    const result = await fetch(`${API_BASE}/api/response-status?${query.toString()}`);
    if (!result.ok) {
      let detail = "";
      try {
        const errorBody = await result.json();
        if (typeof errorBody?.detail === "string") {
          detail = errorBody.detail;
        } else if (Array.isArray(errorBody?.detail)) {
          detail = errorBody.detail.map((item) => item?.msg).filter(Boolean).join(" | ");
        }
      } catch (_ignored) {
        // Keep fallback error text when the server does not return JSON.
      }
      throw new Error(detail || "Could not verify response lock.");
    }
    const body = await result.json();
    const locked = Boolean(body.yesLocked);
    setYesLocked(locked);
    return locked;
  };

  const lockEmailAndContinue = async () => {
    if (!proposal?.proposalId) {
      setResponseStatus("Please wait, loading your page details...");
      return;
    }
    const email = responderEmail.trim().toLowerCase();
    if (!email || !email.includes("@") || !email.includes(".")) {
      setResponseStatus("Please enter a valid email address.");
      return;
    }

    try {
      setResponseStatus("Checking your email...");
      const locked = await checkLockStatus(proposal.proposalId, email);
      window.localStorage.setItem(EMAIL_STORAGE_KEY, email);
      setResponderEmail(email);
      setEmailLocked(true);
      if (locked) {
        setResponseStatus("Yes, always is already locked for this email.");
      } else {
        setResponseStatus("You are in. Now your final yes can be submitted once. ❤");
      }
    } catch (err) {
      // Do not block the user at the gate if lock-check API is temporarily down.
      window.localStorage.setItem(EMAIL_STORAGE_KEY, email);
      setResponderEmail(email);
      setEmailLocked(true);
      setYesLocked(false);
      const errorText = err instanceof Error && err.message ? ` (${err.message})` : "";
      setResponseStatus(
        `Could not verify this email right now${errorText}. You can continue; lock will be checked when you submit.`
      );
    }
  };

  useEffect(() => {
    if (!proposal?.proposalId || !emailLocked || !responderEmail) {
      return;
    }
    checkLockStatus(proposal.proposalId, responderEmail).catch(() => {
      setResponseStatus("Could not verify lock status. You can try again.");
    });
  }, [proposal, emailLocked, responderEmail]);

  const sendResponse = async (answer) => {
    if (!emailLocked) {
      setResponseStatus("Please enter your email first.");
      return;
    }
    if (answer === "yes" && yesLocked) {
      setResponseStatus("Yes, always is already locked for this email.");
      return;
    }

    try {
      setResponseStatus("Sending your reply...");

      const result = await fetch(`${API_BASE}/api/response`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          answer,
          note,
          responderEmail,
          proposalId: proposal.proposalId || "parvee-proposal-v1",
        }),
      });

      if (!result.ok) {
        let detail = "";
        try {
          const errorBody = await result.json();
          if (Array.isArray(errorBody?.detail)) {
            detail = errorBody.detail.map((item) => item?.msg).filter(Boolean).join(" | ");
          } else if (typeof errorBody?.detail === "string") {
            detail = errorBody.detail;
          }
        } catch (_ignored) {
          // Keep fallback message when response is not JSON.
        }
        if (result.status === 409) {
          setYesLocked(true);
          setResponseStatus("Yes, always is already locked for this email.");
          return;
        }
        setResponseStatus(detail ? `Could not save response: ${detail}` : "Oops, something went wrong while saving your reply.");
        return;
      }

      const body = await result.json();
      setResponseStatus(body.message);
      if (answer === "yes") {
        setYesLocked(true);
        setNote("");
        setShowCelebration(true);
      }
    } catch (err) {
      setResponseStatus("Could not reach the server. Please try again.");
    }
  };

  if (error) {
    return <main className="container">{error}</main>;
  }

  if (!proposal) {
    return <main className="container">Loading the love surprise...</main>;
  }

  if (!emailLocked) {
    return (
      <main className="container">
        <section className="card gate-card">
          <p className="eyebrow">A special page only for PARVEE ❤</p>
          <h1>Before we begin...</h1>
          <p>Please enter your email to open the main page.</p>
          <label htmlFor="gate-email" className="note-label">
            Your email address
          </label>
          <input
            id="gate-email"
            type="email"
            className="note-input email-input"
            value={responderEmail}
            onChange={(event) => setResponderEmail(event.target.value)}
            placeholder="yourname@example.com"
            maxLength={320}
          />
          <div className="login-row">
            <button type="button" className="yes-btn" onClick={lockEmailAndContinue}>
              Continue to main page
            </button>
          </div>
          {responseStatus && <p className="status">{responseStatus}</p>}
        </section>
      </main>
    );
  }

  const sorryLines = Array.isArray(proposal.sorryLine)
    ? proposal.sorryLine
    : proposal.sorryLine
      ? [proposal.sorryLine]
      : [];
  const proposalLines = (proposal.proposalLine || "")
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

  return (
    <main className="container">
      <div className="heart-sky" aria-hidden>
        {hearts.map((heart) => (
          <span
            key={heart.id}
            className="heart"
            style={{
              animationDelay: `${heart.delay}s`,
              left: `${heart.left}%`,
              animationDuration: `${heart.duration}s`,
            }}
          >
            ❤
          </span>
        ))}
      </div>

      <div className="sparkle-sky" aria-hidden>
        {sparkles.map((sparkle) => (
          <span
            key={sparkle.id}
            className="sparkle"
            style={{
              left: `${sparkle.left}%`,
              animationDelay: `${sparkle.delay}s`,
              fontSize: `${sparkle.size}px`,
            }}
          >
            ✦
          </span>
        ))}
      </div>

      <section className="card">
        <p className="eyebrow">A special page only for PARVEE ❤</p>
        <button type="button" className="change-email-btn" onClick={changeEmailForTesting}>
          {responderEmail || "Change email (testing)"}
        </button>
        <h1>{proposal.title}</h1>
        <p className="typewriter">{proposal.intro}</p>

        <div className="photo-box">
          <h2>Our Memorable Spots</h2>
          {proposal.photos?.length ? (
            <>
              <div
                className="photo-frame"
                onMouseEnter={() => setIsPhotoPaused(true)}
                onMouseLeave={() => setIsPhotoPaused(false)}
              >
                <button
                  type="button"
                  className="photo-arrow left"
                  onClick={goToPreviousPhoto}
                  aria-label="Previous photo"
                >
                  {"<"}
                </button>
                <img
                  key={proposal.photos[currentPhoto].url}
                  src={proposal.photos[currentPhoto].url}
                  alt="romantic memory"
                  className="romantic-photo fade-in"
                  loading="lazy"
                />
                <button
                  type="button"
                  className="photo-arrow right"
                  onClick={goToNextPhoto}
                  aria-label="Next photo"
                >
                  {">"}
                </button>
              </div>
              <p key={`caption-${currentPhoto}`} className="photo-caption fade-caption">
                {proposal.photos[currentPhoto].caption}
              </p>
              <div className="photo-dots" aria-hidden>
                {proposal.photos.map((_, index) => (
                  <span key={index} className={index === currentPhoto ? "dot active" : "dot"} />
                ))}
              </div>
            </>
          ) : (
            <p>Add your favorite photos in the backend to make this even more personal.</p>
          )}
        </div>

        <div className="shayari-box">
          <h2><p>Ek ladki hai...<br/>
                Jo mujhe chidhati bhi hai (don't forget "acha"), confuse bhi karti hai ("dekhte hai"), aur pata nahi kaise mere din ka favourite part ban gayi hai.
Aur haan, is baar overthinking nahi, dil ki sun raha hu ❤️</p></h2>

          <div className="song-dedication">
            <p className="song-title">A song I dedicate to you ❤</p>
            <audio controls preload="metadata" className="song-player">
              {DEDICATION_SONG_SOURCES.map((source) => (
                <source key={source.src} src={source.src} type={source.type} />
              ))}
              Your browser does not support audio playback.
            </audio>
          </div>
        </div>

        <div className="promise-box">
          <h2>Promises, not just words....</h2>
          <ul>
            {(proposal.promises || []).map((promise, index) => (
              <li key={index}>{promise}</li>
            ))}
          </ul>
        </div>

        <div className={letterOpen ? "letter-box open" : "letter-box"}>
          <button className="letter-toggle" onClick={() => setLetterOpen((prev) => !prev)}>
            {letterOpen ? "Close my apology letter" : "Open my apology letter"}
          </button>
          <ul className="sorry-list">
            {sorryLines.map((line, index) => (
              <li key={index} className="sorry-line">
                {line}
              </li>
            ))}
          </ul>
        </div>

        <div className="proposal-box">
          <p className="proposal-tag">To my favourite person, Sundriii ❤️</p>
          <div className="proposal-copy">
            {proposalLines.map((line, index) => (
              <p key={`proposal-line-${index}`} className="proposal-line">
                {line}
              </p>
            ))}
          </div>
          <h3 className="proposal-question">{proposal.question}</h3>

{/*           <label htmlFor="reply-note" className="note-label">I would love to hear your side too, */}
{/*           </label> */}
          <textarea
            id="reply-note"
            className="note-input"
            value={note}
            onChange={(event) => setNote(event.target.value)}
            onFocus={() => setIsTypingNote(true)}
            onBlur={() => setIsTypingNote(false)}
            placeholder="Write what your heart says..."
            maxLength={10000}
          />

          <div className="actions">
            <button onClick={() => sendResponse("yes")} className="yes-btn" disabled={yesLocked}>
              Yes, always
            </button>
            <button
              type="button"
              onMouseEnter={dodgeTimeButton}
              onFocus={dodgeTimeButton}
              onTouchStart={dodgeTimeButton}
              onClick={onTryNeedTime}
              className="time-btn dodge"
              style={{ transform: `translate(${timeButtonShift.x}px, ${timeButtonShift.y}px)` }}
              aria-disabled="true"
              tabIndex={-1}
            >
              I need a little time
            </button>
          </div>
        </div>

        {responseStatus && <p className="status">{responseStatus}</p>}
        {showCelebration && <p className="celebrate">You just made my whole universe brighter. ❤</p>}
      </section>

      {showCelebration && (
        <div className="wow-overlay" role="dialog" aria-modal="true" aria-label="Love celebration popup">
          <div className="wow-card">
            <p className="wow-title">Wowww! Our love just leveled up! ✨</p>
            <img src={HUG_IMAGE} alt="A romantic couple hug" className="wow-image" />
            <p className="wow-message">You are now locked with RAJAT forever. 🔒❤</p>
            <p className="wow-sub">No escape, only hugs, laughter, and forever love.</p>
            <button onClick={closeCelebration} className="wow-close">
              Hold me tighter
            </button>
          </div>
        </div>
      )}
    </main>
  );
}

export default App;

