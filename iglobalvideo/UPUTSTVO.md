# iGlobalVideo MVP v0 - pokretanje na Windows-u

## Šta aplikacija radi
Pozivni kod → upload (do 3 min) → izbor jezika (ES / DE / PT) → saglasnost za glas →
sinhronizacija → pregled originala i rezultata jedan pored drugog → download videa i SRT titla.

## A. Proba interfejsa (bez troška, 10 minuta)

1. Instaliraj Python 3.12 ili noviji sa python.org.
   Na prvom ekranu instalacije štikliraj **Add python.exe to PATH**.
2. Raspakuj zip u npr. `C:\Projects\iglobalvideo`.
3. Kopiraj `secrets.toml.example` u folder `.streamlit` i preimenuj kopiju u `secrets.toml`.
4. U File Explorer-u otvori folder, klikni u adresnu traku, upiši `powershell` i pritisni Enter.
5. Upiši redom:

       py -m pip install -r requirements.txt
       py -m streamlit run app.py

6. Otvara se browser na `http://localhost:8501`. Pozivni kod: `DEKI-TEST`.

U ovom režimu (`MOCK_MODE = true`) nema prave sinhronizacije: aplikacija vraća isti fajl.
Služi da vidiš tok i izgled.

## B. Prava sinhronizacija

1. Otvori nalog na elevenlabs.io i napravi API ključ.
2. U `.streamlit\secrets.toml` upiši ključ u `ELEVENLABS_API_KEY` i stavi `MOCK_MODE = false`.
3. Zaustavi aplikaciju (Ctrl+C u PowerShell-u) i pokreni ponovo `py -m streamlit run app.py`.
4. Prvi test uradi sa klipom od 20-30 sekundi, da trošak bude zanemarljiv.

Ključ upisuješ samo u taj fajl. Ne šalji ga nikome i ne stavljaj ga na GitHub
(`.gitignore` ga već isključuje).

## C. Podešavanja (sve u secrets.toml)

- `ACCESS_CODES` - jedan kod po testeru, da znaš ko je šta koristio
- `MAX_VIDEO_MINUTES` - najduži dozvoljeni fajl (3)
- `MAX_MINUTES_PER_CODE` - ukupno minuta po kodu (10); brojač se resetuje kad se aplikacija restartuje
- `WATERMARK` - true je jeftinije, ali video nosi vodeni žig
- `FEEDBACK_URL` - link ka formi za utiske; dugme se pojavljuje posle rezultata

## Šta sledi
Da bi testeri pristupili preko linka, aplikacija mora na internet (Streamlit Community Cloud
preko GitHub naloga, besplatno). To radimo kad prava sinhronizacija prođe kod tebe lokalno.
