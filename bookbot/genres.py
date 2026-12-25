"""Picks out which of a book's genres are in English.

Hardcover merges the genres of a book's translations into one list without saying which
language each is in, so an English book can come back as "Paranormal, ロマンチックコメディ,
Commedia romantica, ...". Hardcover has nothing to filter on, so this goes by the name:

- Any letter outside plain A to Z means it isn't English. This covers other alphabets as
  well as accents ("Épique"). It also drops a few rare English ones ("Pokémon (Game)"),
  which only means that the card shows the book's next genre instead.
- Names in plain letters ("Avventura") are looked up in FOREIGN_GENRES, below.

A book with no English genres at all keeps the ones it has (see genres_text in
formatting.py).

If a genre that isn't in English still shows up on a card, add it to FOREIGN_GENRES.
"""


def english_genres(genres: list[str]) -> list[str]:
    """The genres that are in English, in the same order."""
    return [genre for genre in genres if _is_english(genre)]


def _is_english(genre: str) -> bool:
    if any(letter.isalpha() and not letter.isascii() for letter in genre):
        return False
    return genre.strip().lower() not in _FOREIGN


# From the genres Hardcover had on at least 8 books in December 2026. One per line, in any
# mix of capitals. Names that are also used in English ("Manga", "Saga") don't belong here.
FOREIGN_GENRES = """
20. Jahrhundert
Abenteuer
Action & Abenteuer
Action et aventure
Adaptations et performances audio
Adolescentes
Adolescentes e Jovens Adultos
Adolescents et jeunes adultes
Adulte
Afroamericana
Afroamericani
Alternative Geschichte
Amadurecimento
Amicizia
Amizade
Anthologien & Kurzgeschichten
Anthologies et nouvelles
Antologias e Contos
Antologie e racconti brevi
Antropologia
Apresentadores e Celebridades
Artes
Arturiano
Audiolivros Infantis
Autochtones
Autoren
Aventura
Aventuras
Aventure
Avventura
Azione e avventura
Belletristik
Belletristische Darstellung
Beziehungen
Bicicletta
Bien
Bilderbok
Biografia
Biografie e memorie
Biografien & Erinnerungen
Biographie
Bisnis & Karier
Celebridades del entretenimiento
Cidade Pequena e Rural
Ciencias Sociales
Classici
Classique
Classiques
Comedia y humor
Commedia e umorismo
Commedia romantica
Contemporain
Contemporaneo
Contos
Contos de Fada
Contos de Fadas
Crianza y desarrollo personal
Crianza y familia
Cuentos de hadas
Cuentos y leyendas
Desarrollo personal
Desenvolvimento Pessoal
Detectives tradicionales
Detski igri
Di guerra e militare
Distopia
Distopica
Divulgativo/Saggio
Donne
Donne detective
Drachen & Fabelwesen
Dramatisierungen
Dramatizaciones
Dystopien
Dystopique
Elternschaft & Familienleben
Enfants
Engelse fiksie
Ensaio
Epica
Epopea spaziale
Epopeyas
Erfolg im Beruf
Erstkontakt
Espionnage
Esplorazione dello spazio
Esportes
Essai
Esseet
Exploration spatiale
Familienleben
Famille et relations
Fantascienza
Fantascienza tecnologica
Fantasia
Fantasia Sombria
Fantastik
Fantasy & Magie
Fantasy Draghi e creature mitiche
Fantasy e magia
Fantasy et magie
Faroeste
Favole
Feiertage
Femmes
Fiction criminelle
Fiction historique
Fiction sur les animaux
Fiksi
Film- & Fernsehbezug
Filosofia
Fisica e Matematica
Frauen
Frauenliteratur
Freundschaft
Gentechnik
Geschlechterforschung
Gesundheit & Wellness
Guerra e Militar
Guerre
Guerre et militaires
Guide di viaggio
Histoire
Histoire alternative
Historia
Historias alternativas
Historique
Historisch
Historische Krimis
Historische Romane
Hobbydetektive
Horreur
Humoristique
Humour noir
Indigena
Internationale Krimis
Intrattenimento e personaggi famosi
Intriga e Suspense
Investigatori privati
Investigatori tradizionali
Ispirato a film
Jeune Adulte
Jugendliche & Heranwachsende
Justiz
Kaunokirjallisuus
Kinder
Klassiker
Klassikot
Kleinstadt- & Landleben
Krimi
Krimis
Krimis & Thriller
Letteratura e fiction
Letteratura e narrativa
Letteratura mondiale
Liebesromane
Literatur & Belletristik
Literatura Galega
Literatura Mundial
Magischer Realismus
Medizin
Medizin & Forensik
Militaire
Militar
Militare
Misterio
Misterios moderados
Misterios y delitos internacionales
Mit Videospiel-
Mulheres
Multiculturel
Mythen & Legenden
Narrativa
Narrativa contemporanea
Narrativa di crimini
Narrativa di genere
Narrativa femenina
Narrativa femminile
Narrativa letteraria
Narrativa literaria
Narrativa storica
Naturwissenschaften
Negra y suspense
Nord-
Nouvelles
Novela
Novela negra
Occulto
Ocultismo
Oeste americano
Paranormal e Urbano
Paranormale
Patrimonio
Pendidikan
Philosophie
Piccoli centri e rurale
Poesia
Polars
Policier
Policiers et crimes internationaux
Politica
Politici
Politik
Politik & Regierungen
Politique
Polizei
Poliziesco
Post-apocalittici
Post-apocalyptique
Postapokalyptisch
Premier contact
Primeiro Contato
Primer contacto
Primo contatto
Privatdetektive
Procedimientos policiales
Procedure di polizia
Psicologia
Psicologico
Psychologie
Psychothriller
Psykologiset romaanit
Pueblos y campo
Racconti
Realismo magico
Relacionamentos
Relaciones
Relazioni
Romaanit
Roman
Roman policier
Romans et fiction
Romantica
Romantique
Romanze
Romanzo
Romanzo d'amore
Romanzo di formazione
Romanzo fantasy
Saggistica
Saghe
Sains & Teknologi
Satira
Schwarzer Humor
Schwerter & Magie
Science-Fiction et fantasy
Sciences sociales
Scienza
Scienze sociali
Seelische & Geistige Gesundheit
Sejarah & Budaya
Siglo XX
Situations difficiles
Situazioni difficili
Sobrenatural
Sociologia
Sociologie
Soziale Kompetenz
Spionage
Spionaggio
Stati Uniti
Storia
Storia alternativa
Storico
Studi culturali e sociali
Successo personale
Sucesso na Carreira
Superhelden
Surnaturel
Suspense romantica
Suspense romantique
Tecnico/Manuali
Thriller criminal
Thriller di crimini
Thriller e suspense
Thriller e Suspenses
Thrillers domestiques
Tie-Ins de Filmes
Tiere
Traditionelle Krimis
Travail
TV e Videogames
TV e videogiochi
Umorismo nero
Ungdomsromaner
Unterhaltung & Stars
Urbain
Urbana
Viagem no Tempo
Viajes en el tiempo
Vie de famille
Vita familiare
Voyage dans le temps
Weibliche Detektive
Weltraumerkundung
Wissenschaft
Zeitreisen
"""
_FOREIGN = {line.strip().lower() for line in FOREIGN_GENRES.splitlines() if line.strip()}
