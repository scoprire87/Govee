# Govee Plus per Home Assistant

Integrazione personalizzata per Home Assistant che porta nelle luci Govee le funzioni dell'app **Govee Home**:

- **Scene dell'app** (Aurora, Tramonto, …), **scene DIY** create da te nell'app e **snapshot**, tutte nella lista effetti della luce
- **Colore e luminosità dei singoli segmenti** (strisce, lampade e barre RGBIC), con un'entità luce per ogni segmento
- **Effetti personalizzati** creati in Home Assistant: statici, sfumature, arcobaleno, inseguimento, respiro, scintillio, sequenze a fotogrammi
- **Card Lovelace** per selezionare i segmenti e colorarli come nell'app, applicare sfumature e salvare il risultato come effetto
- **API LAN opzionale** per comandi istantanei e animazioni fluide

## Installazione

### HACS (consigliata)
1. HACS → menu ⋮ → *Repository personalizzati* → aggiungi `https://github.com/scoprire87/Govee`, categoria **Integrazione**.
2. Installa **Govee Plus** e riavvia Home Assistant.

### Manuale
Copia la cartella `custom_components/govee_plus` in `/config/custom_components/` e riavvia.

### Configurazione
1. Nell'app Govee Home: *Profilo → ⚙️ Impostazioni → Richiedi API Key*. La chiave arriva per email.
2. In Home Assistant: *Impostazioni → Dispositivi e servizi → Aggiungi integrazione → Govee Plus* e incolla la chiave.

Ogni luce Govee dell'account diventa:
- `light.<nome>`: la luce intera, con tutte le scene e gli effetti nella lista **Effetto**
- `light.<nome>_segmento_N`: un'entità per segmento (solo per i dispositivi RGBIC)

> Può convivere con l'integrazione ufficiale *Govee light local*, che hai già: Govee Plus non apre la porta 4002.
> Se le stesse luci compaiono due volte, puoi disattivare le entità che non ti servono.

## Opzioni (Configura)

| Opzione | Descrizione |
|---|---|
| Intervallo di aggiornamento | Ogni quanto leggere lo stato dal cloud (predefinito 60 s). Il cloud Govee consente **10.000 richieste al giorno** per tutto l'account. |
| Usa l'API LAN | Invia i comandi in rete locale all'IP di ogni luce. Prima attiva *Controllo LAN* nell'app Govee Home per ogni dispositivo, poi assegna un IP fisso dal router. |
| Formato pacchetti segmenti | `33 05 15` va bene per la maggior parte dei modelli RGBIC; se i segmenti via LAN non rispondono prova `33 05 0B`. |
| Intervallo animazioni via cloud | Pausa minima tra i fotogrammi quando un'animazione passa dal cloud. |

**Cloud o LAN?** Le scene dell'app e le scene DIY passano sempre dal cloud, come nell'app. Colori, segmenti ed effetti usano la LAN se hai indicato l'IP, altrimenti il cloud.
Gli effetti **animati** via cloud sono lenti e consumano molte richieste: per gli effetti animati è consigliata la LAN.

## Card dei segmenti

La card viene caricata in automatico. Aggiungila a una dashboard:

```yaml
type: custom:govee-plus-segment-card
entity: light.striscia_salotto
```

- Clic su un segmento per selezionarlo, trascina per selezionarne più di uno, Maiusc+clic per un intervallo
- Scegli un colore (o un preset) e premi **Applica ai selezionati**
- **Luminosità** dei soli segmenti selezionati
- **Sfumatura** tra due colori su tutta la striscia o sui segmenti selezionati
- **Salva come effetto**: salva i colori attuali e li rende disponibili come effetto `★ Nome` su tutte le luci
- Menu **Effetto / scena** per avviare scene dell'app, scene DIY, snapshot ed effetti personalizzati

## Servizi

### Colorare i segmenti
```yaml
action: govee_plus.set_segment_color
target:
  entity_id: light.striscia_salotto
data:
  segments: "0-4,10"      # "all" oppure indici da 0
  rgb_color: [255, 0, 0]
  brightness: 80          # opzionale, 0-100
```

```yaml
action: govee_plus.set_segment_colors
target:
  entity_id: light.striscia_salotto
data:
  colors: [[255, 0, 0], [255, 255, 255], [0, 160, 0]]
  mode: stretch           # stretch | repeat | gradient | exact
```

### Creare un effetto
```yaml
action: govee_plus.save_effect
data:
  name: Tramonto
  type: gradient_flow
  colors: [[255, 60, 0], [255, 0, 120], [80, 0, 255]]
  duration: 10            # secondi per ciclo
  interval: 0.3           # secondi tra i fotogrammi
  brightness: 70
```

Da quel momento l'effetto compare come **★ Tramonto** nella lista effetti di tutte le luci Govee Plus:

```yaml
action: light.turn_on
target:
  entity_id: light.striscia_salotto
data:
  effect: "★ Tramonto"
```

Tipi di effetto disponibili:

| Tipo | Cosa fa | Campi |
|---|---|---|
| `static` | Colori fissi per segmento | `colors` oppure `segments` (un colore per segmento), `fill` |
| `gradient` | Sfumatura fissa | `colors` (almeno 2) |
| `gradient_flow` | Sfumatura che scorre | `colors`, `duration` |
| `rainbow` | Arcobaleno che scorre | `duration` |
| `chase` | Sequenza che scorre lungo la striscia | `colors`, `duration` |
| `breathe` | Respiro, alterna i colori | `colors`, `duration` |
| `twinkle` | Scintillio casuale | `colors`, `interval` |
| `frames` | Fotogrammi passo-passo | `frames: [{colors: [...], hold: 0.5}, …]` |

Esempio a fotogrammi (lampeggio polizia):
```yaml
action: govee_plus.save_effect
data:
  name: Polizia
  type: frames
  frames:
    - colors: [[255, 0, 0], [0, 0, 0]]
      hold: 0.3
    - colors: [[0, 0, 0], [0, 0, 255]]
      hold: 0.3
```

Altri servizi:
- `govee_plus.play_effect`: avvia un effetto per nome, oppure uno definito al volo con il campo `effect`
- `govee_plus.stop_effect`: ferma un'animazione
- `govee_plus.save_segments_as_effect`: salva i colori attuali dei segmenti come effetto
- `govee_plus.delete_effect` / `govee_plus.list_effects`
- `govee_plus.refresh_scenes`: ricarica scene e DIY dopo averne create di nuove nell'app

Gli effetti personalizzati sono salvati in `/config/.storage/govee_plus.effects`.

## Limiti noti

- L'API Govee **non permette di creare scene DIY dentro l'app**: gli effetti creati qui vengono eseguiti da Home Assistant e funzionano solo mentre HA è acceso.
- Il cloud **non restituisce i colori dei singoli segmenti**: lo stato dei segmenti è quello impostato da Home Assistant (stato presunto).
- I comandi LAN per i segmenti usano lo stesso protocollo dell'app, che non è documentato ufficialmente: il formato può cambiare da modello a modello.

## Sviluppo

```bash
pip install pytest pytest-homeassistant-custom-component
pytest
```
