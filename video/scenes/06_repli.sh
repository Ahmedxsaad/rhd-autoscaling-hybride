source video/scenario.sh
tape "./demo.sh arreter"
note "Test du garde-fou : panne de prévision injectée entre t = 60 s et t = 180 s"
tape "./demo.sh repli"
pause 2
tape "./demo.sh rafale-fond"
pause 2
tape "./demo.sh suivre 240"
pause 2
tape "./demo.sh arreter"
pause 2
