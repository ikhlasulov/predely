# Теоремы и ключевые формулировки

> Точные формулировки теорем Гёделя о неполноте из книги «Пределы обоснования».

## Первая теорема о неполноте
**Теорема 1** (первая теорема о неполноте, Гёдель [[129]](https://ikhlasulov.github.io/predely/bibliography.html#b-129)). Пусть система T достаточно сложна и ω-непротиворечива. Существует предложение G_T, для которого
<!--eq-1-->
T⊢ G_T↔¬ Prov_T(⌜ G_T⌝), (1)
и при этом T⊬ G_T и T⊬¬ G_T. Предложение G_T получается леммой о диагонализации для формулы ¬Prov_T(x) и утверждает собственную невыводимость. Истинность его усматривается на мета-уровне, выводимость отсутствует на объектном уровне. Обзор построения в доступном изложении дан Нагелем и Ньюменом [[258]](https://ikhlasulov.github.io/predely/bibliography.html#b-258). Каноническое изложение доказательств — у Булоса, Берджесса и Джеффри [[79]](https://ikhlasulov.github.io/predely/bibliography.html#b-79).
[Полное доказательство →](https://ikhlasulov.github.io/predely/articles/07-pervaya-teorema-o-nepolnote.html#proof-1)
## Лемма о диагонализации
Доказательство опирается на лемму о диагонализации. Для всякой формулы ψ(x) с единственной свободной переменной существует предложение φ, для которого T⊢φ↔ψ(⌜φ⌝). Предложение φ строится по ψ эффективно. Приём построения содержится в доказательстве Гёделя [[129]](https://ikhlasulov.github.io/predely/bibliography.html#b-129). В общем виде лемма выделена Карнапом [[172]](https://ikhlasulov.github.io/predely/bibliography.html#b-172).
Формулировка из раздела 7 «Первая теорема о неполноте».
## Вторая теорема о неполноте
**Теорема 2** (вторая теорема о неполноте, Гёдель; условия — Гильберт и Бернайс [[112]](https://ikhlasulov.github.io/predely/bibliography.html#b-112)). Пусть система T достаточно сложна и содержит арифметику Пеано, а формула Prov_T каноническая. Тогда, если T непротиворечива, T⊬Con(T).
[Полное доказательство →](https://ikhlasulov.github.io/predely/articles/08-vtoraya-teorema-o-nepolnote.html#proof-2)
## Условия выводимости (D1)–(D3)
- (D1) если T⊢φ, то T⊢Prov_T(⌜φ⌝);
- (D2) T⊢Prov_T(⌜φ→ψ⌝)→(Prov_T(⌜φ⌝)→Prov_T(⌜ψ⌝));
- (D3) T⊢Prov_T(⌜φ⌝)→Prov_T(⌜Prov_T(⌜φ⌝)⌝).
Формулировка из раздела 8 «Вторая теорема о неполноте».
## Связанные определения
- [Достаточная сложность](https://ikhlasulov.github.io/predely/terms/dostatochnaya-slozhnost.html)
- [Формальная система](https://ikhlasulov.github.io/predely/terms/formalnaya-sistema.html)
- [Вычислимость](https://ikhlasulov.github.io/predely/terms/vychislimost.html)
- [Синтаксис](https://ikhlasulov.github.io/predely/terms/sintaksis.html)
- [Семантика](https://ikhlasulov.github.io/predely/terms/semantika.html)

