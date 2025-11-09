import React, { useEffect, useState, useRef } from 'react';

/*
Enhanced Flashcard App (single-file prototype)
Features added from your requests:
- Answer by voice (SpeechRecognition)
- Answer by typing (with autocorrect/spellcheck disabled when requested)
- Answer by handwriting (canvas drawing + OCR via tesseract.js)
- Photo import + OCR (tesseract.js) to turn notes/photos into suggested cards
- TTS to read cards aloud
- Satisfying chime when marking a card as known
- Simple Leitner boxes for spaced repetition (boxes 1..5)

How to use in a project:
1) Create a React app (Vite or CRA)
2) Install tesseract.js if you want OCR: npm install tesseract.js
3) Paste this file as src/App.jsx and run the app

Notes & limitations:
- SpeechRecognition (voice answering) works best in Chrome (webkitSpeechRecognition)
- Tesseract.js performs well on typed text; handwriting OCR can work if handwriting is clear
- For production you may later want a cloud OCR or ML handwriting model for better accuracy
*/

// Uncomment to import tesseract when installed
// import { createWorker } from 'tesseract.js';

function App() {
  const [cards, setCards] = useState(() => {
    try { return JSON.parse(localStorage.getItem('flashcards_v3') || '[]'); } catch { return []; }
  });
  const [index, setIndex] = useState(0);
  const [showAnswer, setShowAnswer] = useState(false);
  const [goal, setGoal] = useState(() => Number(localStorage.getItem('goal_score')) || 15);
  const [listening, setListening] = useState(false);
  const recRef = useRef(null);
  const workerRef = useRef(null);
  const canvasRef = useRef(null);
  const drawing = useRef(false);

  useEffect(() => { localStorage.setItem('flashcards_v3', JSON.stringify(cards)); }, [cards]);
  useEffect(() => { localStorage.setItem('goal_score', String(goal)); }, [goal]);

  // Lazy load Tesseract worker
  const initTess = async () => {
    if (workerRef.current) return workerRef.current;
    try {
      const { createWorker } = await import('tesseract.js');
      const worker = createWorker({ logger: m => console.log('tess', m) });
      await worker.load();
      await worker.loadLanguage('fra');
      await worker.initialize('fra');
      workerRef.current = worker;
      return worker;
    } catch (e) {
      console.warn('Tesseract not installed or failed to load', e);
      return null;
    }
  };

  const addCard = (q, a) => {
    const card = { id: Date.now(), question: q, answer: a, box: 1, difficulty: 2, mastered: false };
    setCards(c => [...c, card]);
  };

  const markKnown = (id, known) => {
    setCards(prev => prev.map(c => {
      if (c.id !== id) return c;
      const copy = { ...c, mastered: known };
      if (known) { copy.box = Math.min(5, (copy.box||1) + 1); copy.difficulty = Math.max(1, (copy.difficulty||2) - 1); }
      else { copy.box = 1; copy.difficulty = Math.min(5, (copy.difficulty||2) + 1); }
      return copy;
    }));
    playChime();
    setShowAnswer(false);
    setIndex(i => Math.min(Math.max(0, i+1), Math.max(0, cards.length-1)));
  };

  // Simple TTS
  const speak = text => {
    if (!('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = 'fr-FR'; u.rate = 0.95; u.pitch = 1;
    window.speechSynthesis.speak(u);
  };

  // Voice answer using Web Speech API
  const startVoiceAnswer = () => {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) { alert("Reconnaissance vocale non disponible (utilise Chrome)."); return; }
    if (!recRef.current) {
      const r = new SR(); r.lang = 'fr-FR'; r.interimResults = false; r.maxAlternatives = 1;
      r.onstart = () => setListening(true);
      r.onend = () => setListening(false);
      r.onerror = e => { console.error(e); setListening(false); };
      r.onresult = ev => handleSpoken(ev.results[0][0].transcript);
      recRef.current = r;
    }
    try { recRef.current.start(); } catch(e){ console.warn(e); }
  };
  const stopVoice = () => { if (recRef.current) recRef.current.stop(); setListening(false); };

  const handleSpoken = spoken => {
    const card = cards[index]; if (!card) return;
    const norm = s => s.toLowerCase().replace(/[^a-z\d\u00C0-\u017F ]+/gi,'').trim();
    const target = norm(card.answer); const attempt = norm(spoken);
    const targetWords = target.split(/\s+/).filter(Boolean);
    const matches = targetWords.filter(w => attempt.includes(w));
    const score = targetWords.length ? matches.length / targetWords.length : 0;
    if (score > 0.55) { speak('Très bien !'); markKnown(card.id, true); }
    else { speak('Presque, recommence ou consulte la fiche.'); markKnown(card.id, false); }
  };

  const playChime = () => {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const o = ctx.createOscillator(); const g = ctx.createGain(); o.type='sine';
      const now = ctx.currentTime; o.frequency.setValueAtTime(660, now); o.frequency.exponentialRampToValueAtTime(880, now+0.18);
      g.gain.setValueAtTime(0, now); g.gain.linearRampToValueAtTime(0.12, now+0.01); g.gain.exponentialRampToValueAtTime(0.0001, now+0.5);
      o.connect(g); g.connect(ctx.destination); o.start(now); o.stop(now+0.5);
    } catch(e){ console.warn('audio error', e); }
  };

  // Photo import -> OCR -> create suggested cards
  const handlePhoto = async file => {
    if (!file) return;
    const worker = await initTess(); if (!worker) { alert('OCR non dispo. Installer tesseract.js.'); return; }
    const url = URL.createObjectURL(file);
    try {
      const { data: { text } } = await worker.recognize(url);
      const lines = text.split(/\n+/).map(l=>l.trim()).filter(Boolean);
      for (let i=0;i<lines.length;i+=2){ const q = lines[i]||'Question'; const a = lines[i+1]||'Réponse'; addCard(q,a); }
      URL.revokeObjectURL(url);
      alert('Import OCR terminé — vérifie les fiches.');
    } catch(e){ console.error(e); alert('Erreur OCR'); }
  };

  // Handwriting canvas + OCR
  useEffect(() => {
    const c = canvasRef.current; if (!c) return; const ctx = c.getContext('2d'); ctx.lineCap='round'; ctx.lineJoin='round'; ctx.lineWidth=4; ctx.strokeStyle='#000';
  }, []);
  const startDraw = e => { drawing.current = true; const rect=canvasRef.current.getBoundingClientRect(); const ctx=canvasRef.current.getContext('2d'); ctx.beginPath(); ctx.moveTo((e.touches?e.touches[0].clientX:e.clientX)-rect.left, (e.touches?e.touches[0].clientY:e.clientY)-rect.top); };
  const drawMove = e => { if(!drawing.current) return; const rect=canvasRef.current.getBoundingClientRect(); const ctx=canvasRef.current.getContext('2d'); ctx.lineTo((e.touches?e.touches[0].clientX:e.clientX)-rect.left, (e.touches?e.touches[0].clientY:e.clientY)-rect.top); ctx.stroke(); };
  const endDraw = () => { drawing.current=false; };
  const clearCanvas = () => { const c=canvasRef.current; if(!c) return; const ctx=c.getContext('2d'); ctx.clearRect(0,0,c.width,c.height); };

  const submitHandwriting = async () => {
    const c = canvasRef.current; if(!c) return; const url = c.toDataURL('image/png'); const worker = await initTess(); if(!worker){ alert('OCR non dispo'); return; }
    try{
      const { data: { text } } = await worker.recognize(url);
      if (cards[index]) { const recognized = text.trim(); if (recognized) setCards(prev => prev.map((x,i)=> i===index ? { ...x, answer: recognized } : x)); alert('Écriture reconnue et insérée comme réponse (vérifie).'); }
      else if (text.trim()) addCard('Question (à modifier)', text.trim());
    } catch(e){ console.error(e); alert("Erreur OCR sur l'écriture"); }
  };

  const ordered = [...cards].sort((a,b)=>{ if((a.box||1)!==(b.box||1)) return (a.box||1)-(b.box||1); if(a.mastered!==b.mastered) return a.mastered?1:-1; if(a.difficulty!==b.difficulty) return b.difficulty-a.difficulty; return a.id-b.id; });
  const curr = ordered[index] || null;

  return (
    <div className="min-h-screen bg-gray-50 p-6">
      <h1 className="text-3xl font-bold mb-4">Flashcards — Prototype</h1>

      <div className="mb-4 flex items-center gap-3">
        <label>Objectif (12–20):</label>
        <input type="number" min={12} max={20} value={goal} onChange={e=>setGoal(Math.max(12,Math.min(20,Number(e.target.value)||12)))} className="border p-1 rounded w-20" />
        <button className="ml-2 bg-blue-500 text-white px-3 py-1 rounded" onClick={()=>speak(`Ton objectif est ${goal} sur 20`)}>Prononcer</button>
      </div>

      <div className="grid md:grid-cols-2 gap-6">
        <div>
          <h2 className="text-xl font-semibold mb-2">Ajouter / Importer</h2>
          <CardForm addCard={addCard} />

          <div className="mt-4 bg-white p-3 rounded shadow-sm">
            <label className="font-semibold">Importer photo (OCR):</label>
            <input type="file" accept="image/*" onChange={e=>handlePhoto(e.target.files[0])} />
            <div className="text-xs text-gray-500 mt-2">Conseil: prends la photo bien droite, écriture lisible, fond contrasté.</div>
          </div>

          <h3 className="mt-4 font-semibold">Toutes les fiches</h3>
          <div className="space-y-2 mt-2">
            {ordered.map(c=> (
              <div key={c.id} className="bg-white p-3 rounded shadow-sm flex justify-between">
                <div>
                  <div className="font-semibold">{c.question}</div>
                  <div className="text-sm text-gray-600">{c.answer}</div>
                  <div className="text-xs text-gray-500">Boîte: {c.box} • Diff: {c.difficulty} • {c.mastered? 'Maîtrisée':'À revoir'}</div>
                </div>
                <div className="flex flex-col gap-2">
                  <button className="bg-green-600 text-white px-2 py-1 rounded" onClick={()=>markKnown(c.id, true)}>Je sais</button>
                  <button className="bg-red-500 text-white px-2 py-1 rounded" onClick={()=>markKnown(c.id, false)}>Je ne sais pas</button>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div>
          <h2 className="text-xl font-semibold mb-2">Mode Révision</h2>
          <div className="bg-white p-6 rounded shadow-md">
            {curr ? (
              <>
                <div className="text-lg font-semibold">{curr.question}</div>
                {showAnswer && <div className="mt-3 font-medium">{curr.answer}</div>}

                <div className="mt-4 flex gap-2">
                  <button className="bg-blue-500 text-white px-3 py-1 rounded" onClick={()=>{ setShowAnswer(s=>!s); if(!showAnswer) speak(curr.question); }}>{showAnswer? 'Masquer' : 'Lire la question'}</button>
                  <button className={`px-3 py-1 rounded ${listening? 'bg-yellow-400' : 'bg-indigo-600 text-white'}`} onClick={()=> listening? stopVoice() : startVoiceAnswer()}>{listening? "Arrêter" : "Répondre à voix"}</button>
                  <button className="bg-green-600 text-white px-3 py-1 rounded" onClick={()=>markKnown(curr.id, true)}>Je sais</button>
                  <button className="bg-red-500 text-white px-3 py-1 rounded" onClick={()=>markKnown(curr.id, false)}>Je ne sais pas</button>
                </div>

                <div className="mt-4">
                  <label className="block font-semibold">Ou tape la réponse (auto-correct désactivé):</label>
                  <input className="border p-2 w-full mt-2" placeholder="Tape ta réponse..." autoCorrect="off" autoComplete="off" spellCheck={false} onKeyDown={e=>{ if(e.key==='Enter'){ const val=e.target.value.trim(); if(val){ if(val.toLowerCase().includes((curr.answer||'').toLowerCase().split(' ')[0])){ markKnown(curr.id, true); speak('Réponse correcte'); } else { markKnown(curr.id, false); speak('Réponse différente'); } } } }} />
                </div>

                <div className="mt-4">
                  <label className="block font-semibold">Ou écris à la main, puis OCR:</label>
                  <canvas ref={canvasRef} width={400} height={160} className="border mt-2 touch-pan-y" onMouseDown={startDraw} onMouseMove={drawMove} onMouseUp={endDraw} onMouseLeave={endDraw} onTouchStart={startDraw} onTouchMove={drawMove} onTouchEnd={endDraw} style={{width:'100%',height:160}} />
                  <div className="flex gap-2 mt-2">
                    <button className="bg-gray-200 px-3 py-1 rounded" onClick={clearCanvas}>Effacer</button>
                    <button className="bg-blue-600 text-white px-3 py-1 rounded" onClick={submitHandwriting}>Reconnaître</button>
                  </div>
                </div>

                <div className="mt-3 text-sm text-gray-600">Fiches restantes: {ordered.filter(x=>!x.mastered).length}</div>
                <div className="mt-4"><button className="text-sm underline" onClick={()=>speak("Sauf moi, qui n'ai pas de mémoire.")}>Dire: « Sauf moi, qui n'ai pas de mémoire. »</button></div>
              </>
            ) : <div>Aucune fiche pour la révision.</div>}
          </div>

          <h3 className="mt-4 font-semibold">Statistiques</h3>
          <div className="bg-white p-3 rounded mt-2">
            <div>Fiches totales: {cards.length}</div>
            <div>Fiches maîtrisées: {cards.filter(c=>c.mastered).length}</div>
            <div>Estimation score (heuristique): {estimateScore(cards, goal)} / 20</div>
          </div>
        </div>
      </div>
    </div>
  );
}

function CardForm({ addCard }){
  const [q,setQ]=useState(''); const [a,setA]=useState('');
  const submit=e=>{ e.preventDefault(); if(q&&a){ addCard(q,a); setQ(''); setA(''); } };
  return (
    <form onSubmit={submit} className="bg-white p-4 rounded shadow-sm flex flex-col gap-2">
      <input value={q} onChange={e=>setQ(e.target.value)} placeholder="Question" className="border p-2 rounded" />
      <input value={a} onChange={e=>setA(e.target.value)} placeholder="Réponse" className="border p-2 rounded" />
      <div className="flex gap-2"><button className="bg-blue-600 text-white px-4 py-1 rounded" type="submit">Ajouter</button></div>
    </form>
  );
}

function estimateScore(cards, goal){ if(!cards||cards.length===0) return 0; const mastered=cards.filter(c=>c.mastered).length; const rate=mastered/cards.length; const base=10+rate*10; const diff=(cards.reduce((s,c)=>s+(c.difficulty||2),0)/(cards.length||1))||2; const est=Math.round(base - (diff-2)*1.2); return Math.max(0,Math.min(20,est)); }

export default App;
