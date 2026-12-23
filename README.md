# Perplexity Video Shorts MCP

Server MCP self-hosted che permette a Perplexity di analizzare un video YouTube o una finestra di una live e creare Shorts 9:16 con sottotitoli. Il montaggio usa FFmpeg e la trascrizione, quando necessaria, usa Whisper in locale: non invia video a servizi AI a pagamento e non consuma crediti di generazione video. Il primo uso di Whisper scarica una volta il modello locale scelto.

Il link d'esempio fornito non è stato raggiungibile da questo ambiente. Il design iniziale quindi applica uno stile Shorts leggibile e ad alto contrasto: verticale, crop centrale, sottotitoli grandi con bordo e selezione di momenti con ganci/forte densità di parlato. Personalizza in seguito lo stile ASS in `core.py`.

## Requisiti

- Python 3.10+
- FFmpeg con il filtro `subtitles` (libass)
- `yt-dlp` (installato dal progetto)
- Spazio disco per il modello Whisper, le analisi e i video prodotti

## Avvio locale

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env
```

Imposta `MCP_API_KEY` in `.env` con un token casuale di almeno 32 caratteri, quindi carica le variabili e avvia:

```bash
set -a
. ./.env
set +a
perplexity-video-shorts
```

Il server MCP Streamable HTTP ascolta su `http://localhost:8000/mcp`. Per usarlo da Perplexity deve essere raggiungibile via HTTPS. Pubblicalo solo dietro un reverse proxy HTTPS e mantieni segreto il bearer token; non esporre la porta in chiaro su Internet. La modalità MCP locale consente solo strumenti di editing e analisi di URL YouTube, non accesso generico alla rete.

Imposta anche `PUBLIC_BASE_URL` all'origine HTTPS pubblica (per esempio `https://shorts.example.com`) per ricevere un link di download funzionante nei risultati. I link agli MP4 sono URL-capability: chiunque li possiede può scaricare il file, quindi condividili con attenzione.

## Collegamento a Perplexity

In Perplexity apri **Settings → Connectors → Add custom connector** (il nome dei menu può variare in base al piano), inserisci l'URL HTTPS del server terminante in `/mcp` e configura l'autenticazione HTTP Bearer con il valore di `MCP_API_KEY`. Se il tuo piano non mostra i connettori MCP personalizzati, il server non può essere collegato direttamente a quell'account: puoi comunque usare i comandi da un client MCP compatibile.

## Flusso d'uso e risparmio crediti

1. Invoca `analyze_youtube_video` con il link. Cerca prima sottotitoli esistenti; solo se assenti trascrive in locale. Per una live registra e analizza una finestra di 30–1200 secondi, invece di promettere l'elaborazione dell'intera diretta in tempo reale.
2. Scegli gli indici migliori dalla risposta.
3. Invoca `render_youtube_shorts` con `job_id` e solo gli indici scelti. Omettere `clip_indices` renderizza tutte le proposte.
4. I file vengono salvati in `output/shorts/<job_id>/clip-*/short.mp4` e, se `PUBLIC_BASE_URL` è configurato, il tool restituisce anche un link HTTPS per scaricarli.

Per risparmiare ancora più risorse, chiedi a Perplexity di selezionare prima 1–2 clip e usa `WHISPER_MODEL=tiny` o `base`. Per una trascrizione più precisa puoi selezionare `small` o superiore, a costo di più RAM/tempo. La selezione iniziale è euristica e locale, non una chiamata LLM.

## Istruzioni consigliate per uno Space Perplexity

```text
Se ricevi un link YouTube e l'utente chiede di ricavarne Shorts, usa prima
analyze_youtube_video. Proponi al massimo 3 clip iniziali da 25–45 secondi;
per una live spiega che analizzi solo la finestra registrata. Scegli i momenti
con un inizio comprensibile, un'idea completa e un finale soddisfacente. Se
l'utente chiede direttamente di creare i video, renderizza solo le clip
migliori richieste usando render_youtube_shorts e gli indici restituiti.
Riporta i percorsi dei file creati. Non richiedere una generazione video
esterna, non inviare la trascrizione completa se non serve e segnala che il
crop è centrale e che i sottotitoli automatici vanno revisionati.
```

## Limiti

- La cattura di una live analizza solo il numero di secondi scelto all'avvio dello strumento; non monitora la diretta senza fine.
- Il framing è crop centrale fisso, non segue automaticamente volti o oggetti. Se un volto non è al centro, regola il crop o usa un editor con face tracking.
- La qualità e la disponibilità di download/captions dipendono da YouTube, dal video, dalle restrizioni regionali e dai diritti di accesso dell'utente.
- Usa solo video che hai diritto di scaricare, modificare e pubblicare; sottotitoli automatici e selezione dei momenti possono richiedere revisione.
- Il token protegge le chiamate MCP ma non fornisce TLS: l'HTTPS va configurato sul reverse proxy.
