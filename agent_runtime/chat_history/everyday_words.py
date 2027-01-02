"""The words of a message that tell what it is about: those that are not everyday words in English, German, Spanish,
French, Portuguese or Italian. In a young store counting cannot show yet that a word is common, so they are named here.
Written without accents, as :func:`bare` leaves a text. Words under three letters are never telling."""

from __future__ import annotations

import re
import unicodedata

__layer__ = "policy"
__all__ = ["bare", "telling_words"]

_ENGLISH = frozenset("""
about after again ain all also and any are aren because been before being but can cannot come could couldn day did didn
does doesn doing don done down each even ever every few for from get getting give goes going gone gonna good got great had
hadn has hasn have haven having hello her here hers hey him his how into isn its just know last let like little long look
made make many maybe more most much must need never new nice not now off okay one only other our ours out over own please
put really right said same say see seen she should shouldn show since some something still such sure take tell than thank
thanks that the their theirs them then there these they thing things think this those though through time today tomorrow
too try two under until use used very want wants was wasn way well went were weren what when where which while who whose
why will with without won would wouldn yes yesterday yet you your yours
""".split())
_OTHERS = frozenset("""
aber alle alles als auch auf aus bei beim bis bitte danke dann das dass dein deine dem den denn der des dich dir doch dort
durch ein eine einem einen einer eines einfach etwas euch euer fur ganz gar geht gehen gerade gern gesehen gesagt gibt
habe haben hast hatte hatten heute hier ich ihm ihn ihr ihre immer ins ist jetzt kann kannst kein keine keinen konnte
machen macht mal mehr mein meine mich mir mit morgen muss nach nein nicht nichts noch nur oder ohne schon sehr sein seine
seit sich sie sind soll uber und uns unser unter viel vom von vor wann warum weil weiss wenn werden wer wie wieder will
wir wird wirklich wurde wurden zum zur zwei
ahora algo alguien antes aqui asi aunque bien cada casi como con contigo creo cuando cual dar dice decir del desde despues
dia donde dos ella ellas ellos entonces entre eres esa ese eso esos esta estaba estaban estamos estan estar estas este esto
estos estoy fue fueron gracias haber habia hace hacer hacia han hasta hay hola hoy igual las les los luego manana mas mejor
menos mia mientras mio mis mismo mucha mucho muchos muy nada nadie nos nosotros nuestra nuestro nunca otra otro para pero
poco por porque puede puedo pues que quien quiero quieres saber sabes ser sera siempre sino sobre solo somos soy suya suyo
tal tambien tampoco tan tanto tener tengo tiene tienes toda todas todo todos tus tuya tuyo una unas uno unos usted vamos
ver vez visto voy
alors apres aussi autre avant avec avez avoir avons beaucoup bonjour car cela ces cet cette ceux chaque chez comme dans
depuis des deux dire dit donc elle elles encore est etaient etait etes etre eux faire fait faut ici ils jamais juste leur
leurs lui maintenant mais meme merci mes moi moins mon nos notre nous oui par parce pas peu peut plus pourquoi quand que
quel quelle qui quoi rien sans ses soi sont sous suis sur tes toi ton toujours tous tout toute toutes tres une vais vas
vers veux voila vos votre vous vraiment
agora ainda algum alguma antes aquela aquele aqui assim ate bem coisa com depois dela dele dizer ela elas ele eles essa
esse estao estava estou eram foi foram hoje isso isto ja mais mas mesmo meu minha muito nao nem nenhum nossa nosso num numa
obrigado ola onde ontem outra outro pela pelo pode porque posso quando quem quero sao sem sempre ser seu seus sim sobre
somente sou sua suas tambem tem tenho ter tinha tudo uma vai voce voces vou
abbiamo adesso alla alle allora anche ancora avere aveva bene che chi ciao come con cosa cosi dalla degli del della delle
dopo dove due ecco fare fatto gia gli grazie hai hanno lei loro lui mai meglio mia mio molto nel nella niente noi non
nostro oggi ogni perche piu poi posso prima proprio qualche qualcosa quale quando quella quello questa questo qui sempre
senza sia siamo sono sta stato stata sto sua suo sui tra tutti tutto una uno voglio voi
""".split())
#: Everyday in one of those languages and about something in another (war, son, hat): left out only beside a word of them.
_TWINS = frozenset("""
bin bist die era eran gut hab hat hin man pour sin son war waren warst
""".split())
_WORD = re.compile(r"[^\W_]{3,}")


def bare(text: str) -> str:
    """*text* in small letters and without accents, as the word index reads it, each letter where it stood."""

    return "".join(unicodedata.normalize("NFD", each.lower())[:1] or each for each in text)


def telling_words(text: str) -> list[str]:
    words = dict.fromkeys(_WORD.findall(bare(text)))
    elsewhere = not words.keys().isdisjoint(_OTHERS)
    return [word for word in words if not (word in _ENGLISH or word in _OTHERS or elsewhere and word in _TWINS)]
