import json

data = [
    {\"instruction\": \"Johnny Cash - Hurt\", \"output\": \"I hurt myself today / To see if I still feel / I focus on the pain / The only thing that's real\"},
    {\"instruction\": \"The Stooges - I Wanna Be Your Dog\", \"output\": \"So messed up I want you here / In my room I want you here / Now we're gonna be face-to-face / And I'll lay right down in my favorite place\"},
    {\"instruction\": \"Malaria! - Kaltes Klares Wasser\", \"output\": \"Kaltes klares Wasser / Erfrischt mich / Kaltes klares Wasser\"},
    {\"instruction\": \"Radiohead - Creep\", \"output\": \"But I'm a creep / I'm a weirdo / What the hell am I doing here? / I don't belong here\"},
    {\"instruction\": \"Portishead - Glory Box\", \"output\": \"I'm so tired of playing / Playing with this bow and arrow / Gonna give my heart away / Leave it to the other girls to play\"},
    {\"instruction\": \"The Ink Spots - I Don't Want to Set the World on Fire\", \"output\": \"I don't want to set the world on fire / I just want to start a flame in your heart\"},
    {\"instruction\": \"PJ Harvey - Down by the Water\", \"output\": \"I lost my heart / Under the bridge / To that little girl / So much to live\"},
    {\"instruction\": \"Atoms for Peace - Default\", \"output\": \"It's the same old trap / The same old fear / The same old trap / Just keeping us here\"},
    {\"instruction\": \"Oppenheimer Analysis - The Devil's Dancers\", \"output\": \"Dance the devil's dancers / Dance the devil's dancers / Dance the devil's dancers\"},
    {\"instruction\": \"Kitchen and the Plastic Spoons - Liberty\", \"output\": \"Liberty / Equality / Fraternity / Is it all a dream?\"},
    {\"instruction\": \"Bratmobile - Cool Schmool\", \"output\": \"I don't want to be cool / I don't want to be like you / I don't want to be cool / Schmool!\"},
    {\"instruction\": \"Подорож до Тандадрики\", \"output\": \"Книга про неймовірну подорож героїв до казкової країни Тандадрики, де панують добро і магія.\"}
]

with open('training_data.jsonl', 'a', encoding='utf-8') as f:
    for line in data:
        f.write(json.dumps(line, ensure_ascii=False) + '\\n')
