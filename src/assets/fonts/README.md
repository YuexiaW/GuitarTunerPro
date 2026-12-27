# Bundled fonts

| File | Family / usage | Source | License |
|---|---|---|---|
| `MiSans-VF.ttf` | **MiSans** — global UI & Chinese text | [MiSans official download](https://hyperos.mi.com/font-download/MiSans.zip), extracted unmodified `MiSansVF.ttf` | [MiSans font license](https://hyperos.mi.com/font-download/MiSans字体知识产权许可协议.pdf) · local copy `MiSans-LICENSE.pdf` |
| `Outfit-VF.ttf` | **Outfit** — large numeric/readout displays | [Google Fonts · Outfit](https://github.com/google/fonts/tree/main/ofl/outfit) | SIL Open Font License 1.1 · `Outfit-OFL.txt` |

Fonts are registered in `app/theme.py` (`install_fonts`) via Flet `page.fonts` and applied as
`page.theme` / `page.dark_theme` `font_family`. The MiSans font is bundled for in-app use only;
see the license PDF for redistribution terms.
