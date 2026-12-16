// One-column, ATS-friendly CV layout shared by the classic, modern and compact templates; their style values
// (font, sizes, margins, accent) come from app/render/pdf.py. Adapted from roybipro/resume-tailor
// (MIT, Copyright (c) 2026 Roy Bipro), backend/app/render/templates/classic.typ.
// All user text comes from data.json and is placed as strings, never as markup, so "#", "]", "*" or "$"
// in a CV render literally.
#let data = json("data.json")
#let st = data.style
#let cv = data.cv
#let accent = if st.accent != none { rgb(st.accent) } else { black }

#set page(paper: "a4", margin: (x: st.margin_x * 1mm, y: st.margin_y * 1mm))
#set text(font: st.font, size: st.size * 1pt, hyphenate: false, lang: "en")
#set par(justify: false, leading: st.leading * 1em, spacing: st.leading * 1em)
#set list(marker: [•], indent: 0.5em, body-indent: 0.5em, spacing: st.leading * 0.8em)
#set document(title: if cv.header.name != "" { cv.header.name + " - CV" } else { "CV" })

#show heading.where(level: 1): it => block(above: 1.1em, below: 0.4em, sticky: true)[
  #text(size: st.heading_size * 1pt, weight: "bold", fill: accent, it.body)
  #v(-0.6em)
  #line(length: 100%, stroke: 0.6pt + accent)
]

#let filled(x) = x != none and x != ""
#let lines(s) = s.split("\n").map(l => [#l]).join(linebreak())
#let dates(it) = (it.start, it.end).filter(filled).join(" – ", default: "")

#align(center)[
  #if filled(cv.header.name) { text(size: st.size * 2pt, weight: "bold", cv.header.name) }
  #if filled(cv.header.headline) { linebreak(); cv.header.headline }
  #let contact = (cv.header.location, cv.header.email, cv.header.phone, ..cv.header.links).filter(filled)
  #if contact.len() > 0 { linebreak(); text(size: st.size * 0.95pt, contact.join("  |  ")) }
]

#for section in cv.sections {
  heading(level: 1, section.heading)
  for it in section.items {
    if section.type == "skills" {
      block(above: st.leading * 1em, below: st.leading * 1em)[
        #if filled(it.title) { text(weight: "bold", it.title + ": ") }#it.text
      ]
    } else {
      block(above: st.leading * 1.8em, below: st.leading * 1em)[
        #if filled(it.title) or filled(dates(it)) {
          grid(columns: (1fr, auto), column-gutter: 1em, text(weight: "bold", it.title), dates(it))
        }
        #let sub = (it.org, it.location).filter(filled)
        #if sub.len() > 0 { emph(sub.join(", ")); linebreak() }
        #if filled(it.text) { lines(it.text) }
        #if it.bullets.len() > 0 { list(..it.bullets.map(b => [#b])) }
      ]
    }
  }
}
