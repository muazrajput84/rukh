/* Talk to Rukh: records a short clip in the browser, hands it to Rukh's page as base64, and reads replies aloud with
   the device's own voices. Nothing here talks to any other website: the recording goes to Rukh, which sends it on to
   be written down, and speech is made by the browser itself.

   Every event carries the id of the part of the page that asked for it (the Talk to Rukh panel or the Ask Rukh
   question box), so only that part reacts. */
(function () {
  'use strict';
  var MAX_MS = 40000;          // longest recording
  var MIN_BYTES = 1200;
  var SILENCE_MS = 1500;       // a pause this long after speech ends the recording
  var NO_SPEECH_MS = 8000;     // nothing heard for this long: stop without sending
  var rec = null, stream = null, chunks = [], timer = null, tick = null, started = 0, target = null, cancelled = false;
  var audio = null, meter = null;

  function emit(name, payload) {
    // NiceGUI's page-wide event, picked up by the part of the page that started this.
    if (typeof emitEvent === 'function') emitEvent(name, payload || {});
  }

  function pickType() {
    if (!window.MediaRecorder) return null;
    var types = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/webm', 'audio/mp4'];
    for (var i = 0; i < types.length; i++) {
      try { if (MediaRecorder.isTypeSupported(types[i])) return types[i]; } catch (e) { /* older browsers */ }
    }
    return '';
  }

  function mics(id) {
    return document.querySelectorAll('[data-voice-target="' + id + '"]');
  }

  function setLevel(id, value) {
    var v = Math.max(0, Math.min(1, value)).toFixed(2);
    mics(id).forEach(function (el) { el.style.setProperty('--rz-level', v); });
  }

  function clock() {
    var s = Math.floor((Date.now() - started) / 1000);
    var label = Math.floor(s / 60) + ':' + (s % 60 < 10 ? '0' : '') + (s % 60);
    document.querySelectorAll('[data-voice-clock="' + target + '"]').forEach(function (el) { el.textContent = label; });
  }

  function stopMeter() {
    if (meter) { clearInterval(meter); meter = null; }
    if (audio) { try { audio.close(); } catch (e) { /* already closed */ } audio = null; }
    if (target !== null) setLevel(target, 0);
  }

  function release() {
    if (timer) { clearTimeout(timer); timer = null; }
    if (tick) { clearInterval(tick); tick = null; }
    stopMeter();
    if (stream) { stream.getTracks().forEach(function (t) { t.stop(); }); stream = null; }
  }

  function toBase64(blob) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () { resolve(String(reader.result).split(',')[1] || ''); };
      reader.onerror = reject;
      reader.readAsDataURL(blob);
    });
  }

  // Listens to the microphone level: shows it on the button, stops after a pause once the person has spoken, and
  // gives up when nothing is said at all. Where the browser cannot measure the level, tapping again still sends.
  function watch(id, auto) {
    var Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx || !stream) return;
    try {
      audio = new Ctx();
      if (audio.state === 'suspended' && audio.resume) audio.resume();
      var source = audio.createMediaStreamSource(stream);
      var analyser = audio.createAnalyser();
      analyser.fftSize = 1024;
      source.connect(analyser);
      var data = new Float32Array(analyser.fftSize);
      var floor = 1, heard = false, lastLoud = Date.now(), begin = Date.now();
      meter = setInterval(function () {
        analyser.getFloatTimeDomainData(data);
        var sum = 0;
        for (var i = 0; i < data.length; i++) sum += data[i] * data[i];
        var rms = Math.sqrt(sum / data.length);
        var now = Date.now();
        if (now - begin < 350) { floor = Math.min(floor, rms); return; }  // the room's own noise
        var threshold = Math.min(0.045, Math.max(0.012, floor * 3));
        setLevel(id, rms / (threshold * 4));
        if (rms > threshold) {
          if (!heard) { heard = true; emit('rukh_voice_state', { target: id, state: 'hearing' }); }
          lastLoud = now;
        } else if (auto && heard && now - lastLoud > SILENCE_MS) {
          stop();
        } else if (auto && !heard && now - begin > NO_SPEECH_MS) {
          cancel();
          emit('rukh_voice_error', { target: id, kind: 'silent' });
        }
      }, 80);
    } catch (e) {
      stopMeter();
    }
  }

  async function start(id, auto) {
    if (rec && rec.state !== 'inactive' && target !== id) {
      var previous = target;
      cancel();
      emit('rukh_voice_state', { target: previous, state: 'cancelled' });
    }
    target = id;
    stopSpeaking();
    if (!window.isSecureContext) { emit('rukh_voice_error', { target: id, kind: 'insecure' }); return; }
    var type = pickType();
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || type === null) {
      emit('rukh_voice_error', { target: id, kind: 'unsupported' });
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } });
    } catch (e) {
      var kind = (e && e.name === 'NotAllowedError') ? 'denied' : (e && e.name === 'NotFoundError') ? 'nomic' : 'failed';
      emit('rukh_voice_error', { target: id, kind: kind });
      return;
    }
    chunks = [];
    cancelled = false;
    var options = { audioBitsPerSecond: 24000 };
    if (type) options.mimeType = type;
    try { rec = new MediaRecorder(stream, options); } catch (e) { release(); emit('rukh_voice_error', { target: id, kind: 'unsupported' }); return; }
    var mine = rec;
    rec.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
    rec.onstop = async function () {
      var mime = (mine && mine.mimeType) || type || 'audio/webm';
      var ms = Date.now() - started;
      release();
      if (cancelled) return;
      var blob = new Blob(chunks, { type: mime });
      chunks = [];
      if (blob.size < MIN_BYTES || ms < 600) { emit('rukh_voice_error', { target: id, kind: 'short' }); return; }
      emit('rukh_voice_state', { target: id, state: 'sending' });
      try {
        var data = await toBase64(blob);
        emit('rukh_audio', { target: id, mime: mime, data: data, ms: ms });
      } catch (e) {
        emit('rukh_voice_error', { target: id, kind: 'failed' });
      }
    };
    rec.start();
    started = Date.now();
    clock();
    tick = setInterval(clock, 250);
    timer = setTimeout(stop, MAX_MS);
    watch(id, auto !== false);
    emit('rukh_voice_state', { target: id, state: 'listening' });
  }

  function stop() {
    if (rec && rec.state !== 'inactive') rec.stop();
  }

  function cancel() {
    cancelled = true;
    stop();
    release();
  }

  // Speaking
  // Rukh keeps one voice: the gender the person chose, in English, and the same voice for the whole visit once it has
  // been picked.

  var FEMALE = /\b(female|woman|zira|hazel|susan|heera|kalpana|sonia|libby|maisie|mia|neerja|aria|jenny|michelle|emma|ava|ana|sara|samantha|karen|moira|tessa|fiona|veena|victoria|allison|serena|kate|catherine|isha|swara|linda|eva|clara|natasha|nicole|amy|joanna|salli|kimberly|ivy|kendra|aditi|raveena|nancy|jane|ashley|amber|cora|elizabeth|monica|lekha|zoe|hortense|helena|sabina|hedda|elsa|paulina|irina|anna|lisa|kalani|yasmin|zariyah|leah|luna)\b/i;
  var MALE = /\b(male|man|david|mark|george|ravi|hemant|ryan|thomas|alfie|elliot|oliver|prabhat|guy|davis|tony|jason|eric|christopher|andrew|brian|roger|steffan|daniel|alex|fred|rishi|arthur|aaron|gordon|james|william|madhur|liam|noah|ethan|matthew|joey|justin|kevin|russell|brandon|richard|sean|stefan|connor|mitchell|luke|abeo|chilemba|wanjiku)\b/i;
  // A South Asian English voice first, as students in Pakistan are used to hearing, then British and American.
  var ENGLISH = [/^en[-_]PK/i, /^en[-_]IN/i, /^en[-_]GB/i, /^en[-_]US/i, /^en/i];
  var locked = {};
  var cachedVoices = [];

  function genderOf(voice) {
    var name = voice.name || '';
    if (FEMALE.test(name)) return 'female';
    if (MALE.test(name)) return 'male';
    return '';
  }

  function loadVoices() {
    return new Promise(function (resolve) {
      if (!('speechSynthesis' in window)) { resolve([]); return; }
      var voices = speechSynthesis.getVoices();
      if (voices.length) { cachedVoices = voices; resolve(voices); return; }
      var done = false;
      speechSynthesis.addEventListener('voiceschanged', function () {
        if (!done) { done = true; cachedVoices = speechSynthesis.getVoices(); resolve(cachedVoices); }
      }, { once: true });
      setTimeout(function () { if (!done) { done = true; cachedVoices = speechSynthesis.getVoices(); resolve(cachedVoices); } }, 1500);
    });
  }

  function pickVoice(voices, gender) {
    if (locked[gender]) {
      var kept = voices.filter(function (v) { return v.voiceURI === locked[gender]; })[0];
      if (kept) return kept;
    }
    var best = null, bestScore = Infinity;
    voices.forEach(function (v) {
      var lang = -1;
      for (var i = 0; i < ENGLISH.length; i++) { if (ENGLISH[i].test(v.lang || '')) { lang = i; break; } }
      if (lang < 0) return;
      var g = genderOf(v);
      var gScore = g === gender ? 0 : (g === '' ? 1 : 2);
      var quality = /natural|online|neural|google|premium|enhanced/i.test(v.name) ? 0 : 1;
      var score = gScore * 100 + lang * 10 + quality;
      if (score < bestScore) { best = v; bestScore = score; }
    });
    if (best) locked[gender] = best.voiceURI;
    return best;
  }

  function sentences(text) {
    var parts = String(text || '').match(/[^.!?\n]+[.!?]*/g) || [];
    var out = [];
    parts.forEach(function (p) {
      p = p.trim();
      while (p.length > 220) { var cut = p.lastIndexOf(' ', 220); if (cut < 80) cut = 220; out.push(p.slice(0, cut)); p = p.slice(cut).trim(); }
      if (p) out.push(p);
    });
    return out;
  }

  var speakingFor = null;

  async function speak(text, id, gender) {
    var before = speakingFor;
    speakingFor = id;
    if (!('speechSynthesis' in window)) { emit('rukh_voice_spoken', { target: id, ok: false, reason: 'unsupported' }); return; }
    var voices = await loadVoices();
    if (!voices.length) { emit('rukh_voice_spoken', { target: id, ok: false, reason: 'no-voice' }); return; }
    var voice = pickVoice(voices, gender || 'female');
    if (before !== null && before !== id && speechSynthesis.speaking) {
      emit('rukh_voice_spoken', { target: before, ok: true, reason: 'replaced' });
    }
    speechSynthesis.cancel();
    var lines = sentences(text);
    if (!lines.length) { emit('rukh_voice_spoken', { target: id, ok: true }); return; }
    var finished = false;
    function done(payload) {
      if (finished) return;
      finished = true;
      if (speakingFor === id) speakingFor = null;
      payload.target = id;
      emit('rukh_voice_spoken', payload);
    }
    lines.forEach(function (line, i) {
      var u = new SpeechSynthesisUtterance(line);
      if (voice) { u.voice = voice; u.lang = voice.lang; } else { u.lang = 'en-GB'; }
      u.rate = 1;
      if (i === lines.length - 1) u.onend = function () { done({ ok: true }); };
      u.onerror = function (e) {
        if (e && (e.error === 'interrupted' || e.error === 'canceled')) { done({ ok: true, reason: 'stopped' }); return; }
        done({ ok: false, reason: 'error' });
      };
      speechSynthesis.speak(u);
    });
    // Some systems accept speech but never play it; the page should not wait for ever.
    setTimeout(function () {
      if (!finished && !speechSynthesis.speaking && !speechSynthesis.pending) done({ ok: false, reason: 'no-voice' });
    }, 2500);
  }

  function stopSpeaking() {
    if ('speechSynthesis' in window) speechSynthesis.cancel();
  }

  // Load the list of voices early: some browsers fill it in a moment after the page opens.
  if ('speechSynthesis' in window) { try { loadVoices(); } catch (e) { /* no voices */ } }

  window.rukhVoice = { start: start, stop: stop, cancel: cancel, speak: speak, stopSpeaking: stopSpeaking };
})();
