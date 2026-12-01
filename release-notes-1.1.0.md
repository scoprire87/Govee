## Correzioni
- **Effetti che non funzionavano:** senza LAN ogni effetto su molti segmenti inviava decine di richieste al cloud Govee, che le bloccava (rate limit). Ora Govee Plus usa in automatico l'IP LAN dell'integrazione *Govee light local*.
- Quando il cloud Govee rifiuta le richieste, l'integrazione attende il tempo indicato, mostra un errore chiaro e le entità restano disponibili.
- Via cloud i colori dei segmenti sono ridotti a 5 gruppi; gli effetti animati richiedono la LAN.
- Le scene dell'app vengono ricaricate se all'avvio il cloud era bloccato.

## Novità
- **Modalità musica**: effetti `Musica › …`, servizio `govee_plus.set_music_mode` ed entità *Sensibilità musica* (sui modelli che la espongono nell'API Govee).
- **Effetti divisi in categorie**: Natura, Meteo, Vita, Emozioni, Feste, Musica, DIY, Snapshot, Personalizzati.
- **Card dei segmenti**: menu Categoria + Effetto, avvisi su LAN e limite del cloud.

## Da sapere
- Gli effetti ora si chiamano `Categoria › Nome` (es. `Natura › Aurora`): aggiorna automazioni e script che usano i vecchi nomi. `govee_plus.play_effect` accetta anche il solo nome.
- Dopo l'aggiornamento riavvia Home Assistant e ricarica la pagina del browser.
