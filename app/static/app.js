/**
 * AeroSense - Accessible Client-side Application Logic
 * Strict safe DOM rendering (createElement + textContent), Web Speech API, Dosimetry, and AI Advisory.
 */
(() => {
  'use strict';

  let currentProfileId = null;
  const speechSynthesizer = window.speechSynthesis;
  let currentUtterance = null;
  let isSpeaking = false;

  const createEl = (tag, className = '', text = '') => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  };

  const createHiddenIcon = (emoji) => {
    const span = document.createElement('span');
    span.setAttribute('aria-hidden', 'true');
    span.textContent = `${emoji} `;
    return span;
  };

  const setNarrationButtonLabel = (btn, emoji, label, pressed) => {
    if (!btn) return;
    btn.replaceChildren(createHiddenIcon(emoji), document.createTextNode(label));
    btn.setAttribute('aria-pressed', pressed ? 'true' : 'false');
  };

  const announceStatus = (message) => {
    const announcer = document.getElementById('status-announcer');
    if (announcer) {
      announcer.textContent = message;
    }
  };

  const showError = (message) => {
    const banner = document.getElementById('error-banner');
    if (banner) {
      banner.textContent = message;
      banner.classList.remove('is-hidden');
    }
    announceStatus(message);
  };

  const clearError = () => {
    const banner = document.getElementById('error-banner');
    if (banner) {
      banner.textContent = '';
      banner.classList.add('is-hidden');
    }
  };

  const getSessionToken = async () => {
    let token = sessionStorage.getItem('aerosense_session');
    if (!token) {
      try {
        const res = await fetch('/api/session', { method: 'POST' });
        if (res.ok) {
          const data = await res.json();
          token = data.session_token;
          sessionStorage.setItem('aerosense_session', token);
        }
      } catch (err) {
        console.warn('Session initialization fallback:', err);
      }
    }
    return token;
  };

  const buildAuthHeaders = async (includeJson = true) => {
    const headers = {};
    if (includeJson) headers['Content-Type'] = 'application/json';
    const token = await getSessionToken();
    if (token) headers.Authorization = `Bearer ${token}`;
    return headers;
  };

  // --- Voice Narration (Web Speech API) ---
  const toggleSpeechNarration = () => {
    const btn = document.getElementById('btn-narrate');
    if (!speechSynthesizer) {
      showError('Text-to-Speech is not supported in this browser.');
      return;
    }

    if (isSpeaking) {
      speechSynthesizer.cancel();
      isSpeaking = false;
      setNarrationButtonLabel(btn, '🔊', 'Read Advisory Aloud', false);
      announceStatus('Audio narration stopped.');
      return;
    }

    const narrationSource = document.getElementById('advisory-results');
    if (!narrationSource || narrationSource.classList.contains('is-hidden')) {
      showError('Please generate an action plan before listening to narration.');
      return;
    }

    clearError();
    const textToRead = narrationSource.innerText || narrationSource.textContent || '';
    currentUtterance = new SpeechSynthesisUtterance(textToRead.slice(0, 3000));
    currentUtterance.rate = 1.0;
    currentUtterance.pitch = 1.0;

    currentUtterance.onend = () => {
      isSpeaking = false;
      setNarrationButtonLabel(btn, '🔊', 'Read Advisory Aloud', false);
      announceStatus('Audio narration finished.');
    };

    currentUtterance.onerror = () => {
      isSpeaking = false;
      setNarrationButtonLabel(btn, '🔊', 'Read Advisory Aloud', false);
    };

    speechSynthesizer.speak(currentUtterance);
    isSpeaking = true;
    setNarrationButtonLabel(btn, '⏹️', 'Stop Narration', true);
    announceStatus('Audio narration playing.');
  };

  // --- Form Submission & Advisory Formulation ---
  const handleProfileSubmit = async (e) => {
    e.preventDefault();
    clearError();
    const btnSubmit = document.getElementById('btn-generate-plan');
    btnSubmit.disabled = true;
    btnSubmit.textContent = 'Synthesizing Plan...';
    announceStatus('Synthesizing your personalized air quality advisory...');

    const vulnerableCheckboxes = document.querySelectorAll('input[name="vulnerable"]:checked');
    const vulnerableMembers = Array.from(vulnerableCheckboxes).map((cb) => cb.value);

    const aqiInput = document.getElementById('baseline-aqi').value;
    const payload = {
      household_name: document.getElementById('household-name').value.trim() || 'My Household',
      location_city: document.getElementById('location-city').value.trim() || 'Delhi',
      home_type: document.getElementById('home-type').value,
      cooking_fuel: document.getElementById('cooking-fuel').value,
      commute_mode: document.getElementById('commute-mode').value,
      has_hepa_purifier: document.getElementById('has-hepa').checked,
      vulnerable_members: vulnerableMembers,
      baseline_aqi: aqiInput ? parseInt(aqiInput, 10) : null,
    };

    try {
      const headers = await buildAuthHeaders(true);
      const res = await fetch('/api/advisory', {
        method: 'POST',
        headers,
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const errData = await res.json();
        throw new Error(errData.detail || 'Failed to synthesize advisory.');
      }

      const advisory = await res.json();
      currentProfileId = advisory.profile_id;
      renderAdvisoryResults(advisory);
      announceStatus('Air action plan generated successfully. Impact metrics and routines displayed below.');
    } catch (err) {
      showError(`Error generating advisory: ${err.message}`);
    } finally {
      btnSubmit.disabled = false;
      btnSubmit.textContent = 'Generate Family Air Action Plan';
    }
  };

  // --- Safe DOM Render Helpers ---
  const renderDiurnalTimeline = (windows) => {
    const timelineEl = document.getElementById('diurnal-timeline-list');
    timelineEl.replaceChildren();

    windows.forEach((w) => {
      let severityClass = 'moderate';
      const catLower = w.aqi_category.toLowerCase();
      if (catLower.includes('hazardous') || w.predicted_pm25 > 150) {
        severityClass = 'severe';
      } else if (catLower.includes('optimal') || w.predicted_pm25 < 60) {
        severityClass = 'optimal';
      }

      const item = createEl('div', `timeline-item ${severityClass}`);
      item.appendChild(createEl('div', 'time-badge', w.time_range));

      const pillWrapper = createEl('div');
      pillWrapper.appendChild(createEl('span', `aqi-pill ${severityClass}`, `${w.predicted_pm25} µg/m³`));
      item.appendChild(pillWrapper);

      const details = createEl('div');
      details.appendChild(createEl('strong', '', w.aqi_category));

      const activityDesc = createEl('p', 'timeline-activities');
      activityDesc.append(
        createHiddenIcon('✅'),
        createEl('em', '', 'Safe: '),
        document.createTextNode(w.recommended_activities.join(', ')),
        document.createElement('br'),
        createHiddenIcon('⚠️'),
        createEl('em', '', 'Avoid: '),
        document.createTextNode(w.activities_to_avoid.join(', ')),
      );
      details.appendChild(activityDesc);
      item.appendChild(details);
      timelineEl.appendChild(item);
    });
  };

  const renderRoutines = (routineData) => {
    const routinesList = document.getElementById('routines-list');
    routinesList.replaceChildren();
    const routines = [
      routineData.commute_routine,
      routineData.school_routine,
      routineData.exercise_routine,
      routineData.ventilation_routine,
    ];

    routines.forEach((r) => {
      const card = createEl('div', 'routine-card');
      const header = createEl('div', 'routine-header');
      header.append(
        createEl('span', 'routine-title', r.activity_name),
        createEl('span', 'routine-badge', `Saved ${r.pm25_exposure_saved_pct}% Exposure`),
      );

      const timing = createEl('p', 'routine-timing');
      timing.append(
        createEl('del', 'routine-old-time', r.standard_time),
        document.createTextNode(' '),
        createHiddenIcon('➡️'),
        createEl('strong', 'routine-new-time', r.optimized_time),
      );

      card.append(header, timing, createEl('p', 'routine-reasoning', r.reasoning));
      routinesList.appendChild(card);
    });
  };

  const renderIAQHacks = (hacks) => {
    const hacksList = document.getElementById('iaq-hacks-list');
    hacksList.replaceChildren();

    hacks.forEach((h) => {
      const hackEl = createEl('div', 'hack-item');
      const header = createEl('div', 'hack-header');
      header.append(
        createEl('h3', 'hack-title', h.hack_name),
        createEl('span', 'routine-badge hack-badge-cut', `~${h.pm25_reduction_pct}% PM2.5 Cut`),
      );

      const meta = createEl('div', 'hack-meta');
      const addMeta = (label, value) => {
        const span = createEl('span');
        span.append(createEl('strong', '', `${label}: `), document.createTextNode(value));
        meta.appendChild(span);
      };
      addMeta('Category', h.category);
      addMeta('Difficulty', h.difficulty);
      addMeta('Estimated Cost', `$${h.estimated_cost_usd.toFixed(2)}`);

      const equip = createEl('p');
      equip.append(createEl('strong', '', 'Required Equipment: '), document.createTextNode(h.equipment_needed.join(', ')));

      const stepsList = createEl('ol', 'hack-steps');
      h.step_by_step_instructions.forEach((step) => {
        stepsList.appendChild(createEl('li', '', step));
      });

      hackEl.append(header, meta, equip, stepsList);
      hacksList.appendChild(hackEl);
    });
  };

  const renderAlternatives = (alternatives) => {
    const tableBody = document.getElementById('alternatives-tbody');
    tableBody.replaceChildren();

    alternatives.forEach((alt) => {
      const tr = createEl('tr');
      const oldCell = createEl('td');
      oldCell.appendChild(createEl('del', '', alt.current_habit));

      tr.append(
        createEl('td', 'table-cat', alt.habit_category),
        oldCell,
        createEl('td', 'table-alt', alt.recommended_alternative),
        createEl('td', '', `${alt.annual_co2_kg_saved.toLocaleString()} kg`),
        createEl('td', '', `${alt.local_pm25_averted_grams.toLocaleString()} g`),
        createEl('td', '', alt.cost_implication),
      );
      tableBody.appendChild(tr);
    });
  };

  const renderAdvisoryResults = (data) => {
    const resultsContainer = document.getElementById('advisory-results');
    resultsContainer.classList.remove('is-hidden');

    document.getElementById('metric-lung-dose').textContent = `${data.impact.daily_pm25_lung_dose_avoided_ug.toLocaleString()} µg`;
    document.getElementById('metric-cigs').textContent = `${data.impact.equivalent_cigarettes_avoided.toLocaleString()}`;
    document.getElementById('metric-co2').textContent = `${data.impact.annual_co2_saved_kg.toLocaleString()} kg`;
    document.getElementById('metric-risk').textContent = `${data.impact.respiratory_risk_reduction_pct}%`;

    renderDiurnalTimeline(data.routines.diurnal_windows);
    renderRoutines(data.routines);
    renderIAQHacks(data.iaq_hacks.hacks);
    renderAlternatives(data.alternatives.alternatives);

    resultsContainer.scrollIntoView({ behavior: 'smooth' });
  };

  // --- Download Markdown Dossier (Authenticated) ---
  const downloadDossier = async () => {
    if (!currentProfileId) {
      showError('Please generate an advisory plan first.');
      return;
    }

    clearError();
    try {
      const headers = await buildAuthHeaders(false);
      const res = await fetch(`/api/advisory/${currentProfileId}/dossier`, { headers });
      if (!res.ok) throw new Error('Failed to download dossier.');

      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `aerosense_action_plan_${currentProfileId.slice(0, 8)}.md`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      announceStatus('Action plan Markdown dossier downloaded.');
    } catch (err) {
      showError(`Download failed: ${err.message}`);
    }
  };

  // --- Conversational Q&A ---
  const handleConsultation = async (e) => {
    e.preventDefault();
    if (!currentProfileId) {
      showError('Please generate an air action plan first so AeroSense can contextualize advice.');
      return;
    }

    const input = document.getElementById('consult-question');
    const question = input.value.trim();
    if (!question) return;

    clearError();
    const chatList = document.getElementById('chat-history');
    chatList.appendChild(createEl('div', 'chat-bubble user', question));
    input.value = '';

    const assistantMsg = createEl('div', 'chat-bubble assistant', 'AeroSense is consulting atmospheric and health models...');
    chatList.appendChild(assistantMsg);

    try {
      const headers = await buildAuthHeaders(true);
      const res = await fetch(`/api/advisory/${currentProfileId}/ask`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ question }),
      });
      if (!res.ok) throw new Error('Failed to get consultation.');
      const data = await res.json();
      assistantMsg.textContent = data.answer;
      announceStatus('AeroSense replied to your question.');
    } catch (err) {
      assistantMsg.textContent = `Error: ${err.message}`;
      showError(`Consultation error: ${err.message}`);
    }
  };

  // --- Vision Inspection ---
  const handleVisionInspection = async (e) => {
    e.preventDefault();
    const fileInput = document.getElementById('vision-file');
    if (!fileInput.files || fileInput.files.length === 0) {
      showError('Please select an image file first.');
      return;
    }

    clearError();
    const formData = new FormData();
    formData.append('file', fileInput.files[0]);
    formData.append('prompt', 'Inspect outdoor haze level, estimated visibility, and safety precautions.');

    const visionResult = document.getElementById('vision-result');
    visionResult.classList.remove('is-hidden');
    visionResult.textContent = 'Analyzing image with Multimodal AI...';

    try {
      const headers = await buildAuthHeaders(false);
      const res = await fetch('/api/vision/inspect', {
        method: 'POST',
        headers,
        body: formData,
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || 'Vision analysis failed.');
      }
      const data = await res.json();
      visionResult.textContent = data.analysis;
      announceStatus('Vision analysis completed.');
    } catch (err) {
      visionResult.textContent = `Error: ${err.message}`;
      showError(`Vision inspection failed: ${err.message}`);
    }
  };

  // --- Event Listeners Setup ---
  document.addEventListener('DOMContentLoaded', () => {
    const form = document.getElementById('profile-form');
    if (form) form.addEventListener('submit', handleProfileSubmit);

    const btnNarrate = document.getElementById('btn-narrate');
    if (btnNarrate) btnNarrate.addEventListener('click', toggleSpeechNarration);

    const btnDownload = document.getElementById('btn-download-dossier');
    if (btnDownload) btnDownload.addEventListener('click', downloadDossier);

    const consultForm = document.getElementById('consult-form');
    if (consultForm) consultForm.addEventListener('submit', handleConsultation);

    const visionForm = document.getElementById('vision-form');
    if (visionForm) visionForm.addEventListener('submit', handleVisionInspection);
  });
})();
