// Plantilla del manual de TradeoInsano para Pandoc -> Typst.
// Variables: title, subtitle, version, date, body (y toc propio).

#let accent = rgb("#7c5cff")
#let accent-soft = rgb("#efeafd")
#let ink = rgb("#15151a")
#let muted = rgb("#61616e")
#let rule = rgb("#e3e0ee")

#set document(title: "TradeoInsano — Manual de uso y operación", author: "TradeoInsano")
#set page(
  paper: "a4",
  margin: (x: 21mm, y: 22mm),
  numbering: none,
)
#set text(font: ("Georgia", "Cambria"), size: 10.5pt, fill: ink, lang: "es", region: "DO", hyphenate: false)
#set par(justify: true, leading: 0.74em, spacing: 1.08em)
#set list(indent: 1.1em, body-indent: 0.45em)
#set enum(indent: 1.1em, body-indent: 0.45em)

// ---------- Portada ----------
#page(fill: rgb("#0b0b10"), margin: (x: 24mm, y: 26mm))[
  #set text(fill: rgb("#f4f2ff"))
  #v(6mm)
  #text(font: "Segoe UI", size: 46pt, weight: "bold", fill: accent)[T]
  #v(2mm)
  #text(font: "Segoe UI", size: 30pt, weight: "bold")[TradeoInsano]
  #v(3mm)
  #line(length: 62%, stroke: 2pt + accent)
  #v(5mm)
  #text(font: "Segoe UI", size: 15pt, fill: rgb("#cfc9ee"))[Manual de uso y operación]
  #v(1fr)
  #text(font: "Segoe UI", size: 9pt, fill: rgb("#8f89ad"))[
    Versión $version$ · $date$ \
    Guía personal de uso y operación \
    No ejecuta órdenes · No es asesoría financiera
  ]
]

// La portada no cuenta: la primera página de contenido es la 1.
#counter(page).update(1)
#set page(footer: context align(center)[
  #text(font: "Segoe UI", size: 7.8pt, fill: muted)[
    TradeoInsano · Manual de uso y operación #h(6pt) · #h(6pt) #counter(page).display("1 / 1", both: true)
  ]
])

// ---------- Índice ----------
#outline(title: [Índice], depth: 1, indent: 0.6em)
#pagebreak()

// ---------- Títulos ----------
#show heading: set text(font: "Segoe UI", fill: ink)

#show heading.where(level: 1): it => {
  pagebreak(weak: true)
  block(above: 0pt, below: 15pt)[
    #text(size: 21pt, weight: "bold")[#it.body]
    #v(5pt)
    #line(length: 100%, stroke: 1.4pt + accent)
  ]
}

#show heading.where(level: 2): it => block(above: 15pt, below: 5pt)[
  #text(size: 13.5pt, weight: "semibold")[#it.body]
]

#show heading.where(level: 3): it => block(above: 11pt, below: 3pt)[
  #text(size: 11pt, weight: "semibold", fill: rgb("#3f3f4d"))[#it.body]
]

// ---------- Cajas de aviso (blockquote) ----------
#show quote.where(block: true): it => block(
  width: 100%,
  fill: accent-soft,
  stroke: (left: 3pt + accent),
  inset: (left: 11pt, right: 10pt, top: 8pt, bottom: 8pt),
  radius: (right: 3pt),
  above: 8pt,
  below: 8pt,
)[#it.body]

// ---------- Tablas ----------
#set table(
  inset: (x: 4pt, y: 3.2pt),
  align: left,
  stroke: (x, y) => (
    top: if y == 0 { 1pt + accent } else { none },
    bottom: if y == 0 { 0.6pt + rgb("#bdb5e6") } else { 0.4pt + rule },
  ),
)

#show figure.where(kind: table): it => align(left)[
  #block(above: 9pt, below: 11pt)[
    #set text(size: 8.7pt, font: "Segoe UI")
    #set par(justify: false)
    #set table(fill: (x, y) => if y == 0 { rgb("#f1edfd") } else { none })
    #it
  ]
]

#show figure.where(kind: image): set block(breakable: false, above: 9pt, below: 11pt)
#show figure.where(kind: image): set image(width: 100%)
#show figure.caption: set text(size: 8.4pt, fill: muted, font: "Segoe UI")

// ---------- Código ----------
#show raw.where(block: true): it => block(
  width: 100%,
  fill: rgb("#f4f3f7"),
  stroke: (left: 2.5pt + rgb("#c9c3e8")),
  inset: (x: 10pt, y: 8pt),
  radius: (right: 3pt),
  above: 8pt,
  below: 9pt,
)[
  #set text(font: ("Consolas", "Cascadia Mono"), size: 8.4pt, fill: rgb("#2a2a33"))
  #it
]

#show raw.where(block: false): set text(
  font: ("Consolas", "Cascadia Mono"),
  size: 0.9em,
  fill: rgb("#3a2f6b"),
)

// ---------- Otros ----------
#show link: set text(fill: rgb("#5b3fd6"))
#show link: underline
#show strong: set text(weight: "bold")

$body$
