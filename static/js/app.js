/* Audio is enabled by an explicit user gesture (browser autoplay policy). */
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const signedIn = document.body.classList.contains("signed-in");
  const base = document.body.dataset.audioBase;
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const speech = window.speechSynthesis;
  // A saved browser-storage flag is NOT proof of autoplay permission.
  // Keep one audio context alive in this document after a genuine click.
  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  const buffers = new Map();
  let context = null, source = null, media = null, repeat = null;
  let audioEnabled = false, activeDose = null, polling = false, submitting = false, run = 0;

  function setAudioState(enabled) {
    audioEnabled = enabled;
    if ($("enable-audio")) {
      $("enable-audio").textContent = enabled ? "✓ Alarm sound enabled" : "Enable alarm sound";
    }
  }

  function stopSound() {
    run++;
    clearInterval(repeat); repeat = null;
    if (source) {
      const old = source; source = null;
      old.onended = null;
      try { old.stop(); } catch (_) {}
      try { old.disconnect(); } catch (_) {}
    }
    if (media) { media.onended = null; media.pause(); }
    if (speech) speech.cancel();
    // Do not suspend or close the context: the next scheduled reminder needs it.
  }

  function getContext() {
    if (!AudioContextClass) return null;
    if (!context || context.state === "closed") {
      context = new AudioContextClass();
      context.addEventListener("statechange", () => {
        setAudioState(context.state === "running");
        if (context.state !== "running" && activeDose && $("alarm-dialog")?.open) {
          $("alarm-error").textContent = "Sound paused. Tap Play reminder to resume.";
        }
      });
    }
    return context;
  }

  async function getBuffer(ctx, file) {
    if (!buffers.has(file)) {
      const pending = fetch(base + file + ".wav", {cache:"force-cache"})
        .then(response => {
          if (!response.ok) throw new Error("Reminder audio file missing (HTTP " + response.status + ").");
          return response.arrayBuffer();
        })
        .then(bytes => ctx.decodeAudioData(bytes));
      buffers.set(file, pending);
      pending.catch(() => buffers.delete(file));
    }
    return buffers.get(file);
  }

  // The resume call happens synchronously inside a real click handler.
  // Only the resolved, running audio context can enable timed playback.
  async function unlockContext(ctx) {
    if (ctx.state === "running") return true;
    let timer;
    try {
      const resumed = ctx.resume();
      await Promise.race([
        resumed,
        new Promise((_, reject) => {
          timer = setTimeout(() => reject(new Error("Tap Enable alarm sound again.")), 2500);
        })
      ]);
      return ctx.state === "running";
    } catch (_) { return false; }
    finally { clearTimeout(timer); }
  }

  function soundFailure(message, loop) {
    if (loop && $("alarm-dialog")?.open) $("alarm-error").textContent = message;
    return false;
  }

  function pickVoice(preference, exact) {
    const voices = speech ? speech.getVoices() : [];
    if (exact) {
      const selected = voices.find(v => v.name === exact);
      if (selected) return selected;
    }
    const preferredLang = voices.filter(v => /^(ur|hi)(-|_)/i.test(v.lang));
    const male = /\b(male|david|mark|ravi|hemant|guy|daniel|ryan|arjun)\b/i;
    const female = /\b(female|zira|hazel|heera|swara|samantha|aria|jenny|neerja)\b/i;
    const pattern = preference === "male" ? male : female;
    return preferredLang.find(v => pattern.test(v.name)) || voices.find(v => pattern.test(v.name)) ||
      preferredLang[0] || voices.find(v => v.default) || voices[0];
  }

  function speak(text, preference, exact) {
    if (!speech || !window.SpeechSynthesisUtterance) return;
    const utterance = new SpeechSynthesisUtterance(text);
    const voice = pickVoice(preference, exact);
    if (voice) {
      utterance.voice = voice;
      utterance.lang = voice.lang;
    } else { utterance.lang = "ur-PK"; }
    utterance.rate = 0.88;
    utterance.pitch = preference === "male" ? 0.85 : 1.05;
    speech.speak(utterance);
  }

  async function play(ring, preference, exact, dose, loop, fromClick = false) {
    stopSound();
    const ticket = run;
    if (!base) return false;
    // Use the bundled spoken prompt for reliable male/female speech, even offline.
    // Optional installed speech still announces the particular medicine and dosage.
    ring = ["gentle","chime","bright"].includes(ring) ? ring : "gentle";
    preference = preference === "male" ? "male" : "female";
    const file = ring + "_" + preference;
    const voice = pickVoice(preference, exact);
    const details = dose ? dose.name + ". " + dose.dosage + "." : "";

    function announceDetails() {
      if (ticket === run && (!loop || activeDose?.id === dose.id) && voice && details) {
        speak(details, preference, exact);
      }
    }

    function stillCurrent() {
      return ticket === run && (!loop || activeDose?.id === dose.id);
    }

    let ctx;
    try { ctx = getContext(); } catch (_) { ctx = null; }

    if (ctx) {
      if (fromClick) {
        // Call resume immediately in the click stack, before fetching WAV bytes.
        const unlocked = await unlockContext(ctx);
        if (!stillCurrent()) return false;
        setAudioState(unlocked);
      }
      if (ctx.state !== "running") {
        setAudioState(false);
        return soundFailure("Tap Play reminder to enable sound on this page.", loop);
      }

      let buffer;
      try { buffer = await getBuffer(ctx, file); }
      catch (error) {
        return soundFailure("Could not load the reminder audio. Check the static/audio folder.", loop);
      }
      if (!stillCurrent()) return false;
      if (ctx.state !== "running") {
        setAudioState(false);
        return soundFailure("Sound paused. Tap Play reminder to resume.", loop);
      }

      function playBuffer() {
        if (!stillCurrent()) return;
        if (ctx.state !== "running") {
          setAudioState(false);
          clearInterval(repeat); repeat = null;
          soundFailure("Sound paused. Tap Play reminder to resume.", loop);
          return;
        }
        if (source) {
          source.onended = null;
          try { source.stop(); source.disconnect(); } catch (_) {}
          source = null;
        }
        const node = ctx.createBufferSource();
        const gain = ctx.createGain();
        node.buffer = buffer;
        gain.gain.value = 0.8;
        node.connect(gain);
        gain.connect(ctx.destination);
        source = node;
        node.onended = () => {
          try { node.disconnect(); gain.disconnect(); } catch (_) {}
          if (source === node) source = null;
          announceDetails();
        };
        node.start(0);
      }
      try { playBuffer(); }
      catch (_) {
        return soundFailure("Could not start audio. Tap Play reminder to retry.", loop);
      }
      setAudioState(true);
      if (loop) {
        $("alarm-error").textContent = "";
        repeat = setInterval(playBuffer, 18000);
      }
      return true;
    }

    // Older-browser fallback. Retain the same element across alarms.
    if (!fromClick && !audioEnabled) {
      return soundFailure("Tap Play reminder to enable sound on this page.", loop);
    }
    try {
      if (!media) media = new Audio();
      const path = base + file + ".wav";
      if (!media.src.endsWith(path)) media.src = path;
      media.volume = 0.8;
      media.currentTime = 0;
      media.onended = announceDetails;
      await media.play();
      if (!stillCurrent()) return false;
      setAudioState(true);
      if (loop) {
        $("alarm-error").textContent = "";
        repeat = setInterval(() => {
          if (!stillCurrent()) return;
          media.currentTime = 0;
          media.play().catch(() => {
            setAudioState(false);
            clearInterval(repeat); repeat = null;
            soundFailure("Tap Play reminder to resume sound.", loop);
          });
        }, 18000);
      }
      return true;
    } catch (_) {
      setAudioState(false);
      return soundFailure("Audio could not start. Tap Play reminder and check site sound permissions.", loop);
    }
  }

  async function enableSound() {
    const ok = await play(document.body.dataset.ring, document.body.dataset.voice,
                          document.body.dataset.voiceName, activeDose, Boolean(activeDose), true);
    // Availability remains true if the context is running but a file failed to load.
    if (!ok && !audioEnabled && $("alarm-dialog")?.open &&
        !$("alarm-error").textContent) {
      $("alarm-error").textContent = "Tap Play reminder again to enable sound.";
    }
  }

  function showDose(dose) {
    activeDose = dose;
    $("alarm-name").textContent = dose.name;
    $("alarm-details").textContent = dose.dosage + " · " + dose.food + " · " + dose.scheduled_at.slice(11,16);
    $("alarm-error").textContent = audioEnabled ? "" : "Tap Play reminder once to enable sound on this page.";
    $("alarm-dialog").showModal();
    if (audioEnabled) play(document.body.dataset.ring,document.body.dataset.voice,document.body.dataset.voiceName,dose,true);
  }

  async function poll() {
    if (!signedIn || polling || submitting) return;
    polling = true;
    try {
      const response = await fetch("/api/reminders", {cache:"no-store"});
      if (!response.ok) return;
      const doses = await response.json();
      if (activeDose && !doses.some(d => d.id === activeDose.id)) {
        stopSound(); activeDose = null; $("alarm-dialog").close();
      }
      if (!activeDose && doses.length) showDose(doses[0]);
    } catch (_) { /* retry on next poll */ }
    finally { polling = false; }
  }

  async function record(id, action) {
    if (submitting) return;
    submitting = true;
    try {
      const response = await fetch("/api/doses/" + id, {
        method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded","X-CSRF-Token":csrf},
        body:new URLSearchParams({action})
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Could not record the dose.");
      stopSound(); activeDose = null;
      if ($("alarm-dialog")?.open) $("alarm-dialog").close();
      // Re-render the schedule/history area without refreshing the document.
      // A full page reload would discard the unlocked audio context.
      if (["/dashboard", "/history"].includes(location.pathname)) {
        try {
          const refreshed = await fetch(location.href, {cache:"no-store"});
          if (refreshed.ok && !refreshed.redirected) {
            const html = new DOMParser().parseFromString(await refreshed.text(), "text/html");
            const freshMain = html.querySelector("main.main");
            const currentMain = document.querySelector("main.main");
            if (freshMain && currentMain) currentMain.replaceChildren(...freshMain.childNodes);
          }
        } catch (_) { /* the response is already saved; a later refresh can update the view */ }
      }
    } catch (error) {
      if ($("alarm-dialog")?.open) $("alarm-error").textContent = error.message;
      else window.alert(error.message);
    } finally { submitting = false; poll(); }
  }

  if (signedIn) {
    setAudioState(false);
    $("enable-audio").addEventListener("click",enableSound);
    $("play-current").addEventListener("click",enableSound);
    $("silence-alarm").addEventListener("click",stopSound);
    $("alarm-dialog").addEventListener("cancel",e => e.preventDefault());
    $("menu-toggle").addEventListener("click",() => $("sidebar").classList.toggle("open"));
    document.querySelectorAll("[data-dose-action]").forEach(button => button.addEventListener("click",() => {
      if (activeDose) record(activeDose.id,button.dataset.doseAction);
    }));
    document.addEventListener("click", event => {
      const button = event.target.closest?.("[data-record-id]");
      if (button) record(button.dataset.recordId, button.dataset.recordAction);
    });
    poll(); setInterval(poll,5000);
  }

  if ($("scan-file")) {
    let objectUrl;
    $("scan-file").addEventListener("change",() => {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      const file = $("scan-file").files[0];
      $("scan-preview").hidden = !file;
      if (file) {objectUrl = URL.createObjectURL(file); $("scan-preview").src = objectUrl;}
    });
  }
  if ($("preview-saved")) $("preview-saved").addEventListener("click", () =>
    play(document.body.dataset.ring,document.body.dataset.voice,document.body.dataset.voiceName,null,false,true));
  if ($("voice-name")) {
    function loadVoices() {
      const select = $("voice-name"), saved = select.value || select.dataset.saved;
      select.replaceChildren(new Option("Bundled male/female prompt (automatic)",""));
      const voices = speech ? speech.getVoices() : [];
      for (const voice of voices) select.add(new Option(voice.name+" ("+voice.lang+")",voice.name));
      if (voices.some(v => v.name===saved)) select.value = saved;
      $("voice-info").textContent = voices.length ? voices.length+" system voices available for medicine details." : "No system voices detected. Bundled male/female voice prompts still work.";
    }
    loadVoices(); if (speech) speech.addEventListener("voiceschanged",loadVoices);
    $("preview-alarm").addEventListener("click",async () => {
      const ok = await play($("ringtone").value,$("voice-preference").value,$("voice-name").value,null,false,true);
      const v=pickVoice($("voice-preference").value,$("voice-name").value);
      $("voice-info").textContent = ok ? "Playing bundled voice and ringtone preview." + (v ? " Medicine details voice: "+v.name : "") : "Audio unavailable. Click Preview again and check site sound settings.";
    });
    $("theme-choice").addEventListener("change",() => document.documentElement.dataset.theme = $("theme-choice").value);
  }
  document.addEventListener("submit", event => {
    const form = event.target;
    if (form.matches?.("form[data-confirm]") && !confirm(form.dataset.confirm)) event.preventDefault();
  });
  window.addEventListener("pagehide",stopSound);
})();
