import json

lyrics = [
    {\"instruction\": \"David Bowie - Space Oddity\", \"output\": \"Ground Control to Major Tom / Take your protein pills and put your helmet on\"},
    {\"instruction\": \"Talking Heads - Psycho Killer\", \"output\": \"I can't seem to face up to the facts / I'm tense and nervous and I can't relax\"},
    {\"instruction\": \"B52s - Rock Lobster\", \"output\": \"We were at a party / His ear lobe fell in the deep / Someone reached in and grabbed it / It was a rock lobster!\"},
    {\"instruction\": \"The Birthday Party - Release the Bats\", \"output\": \"Release the bats / (Party's over) / Release the bats / (Party's over)\"},
    {\"instruction\": \"Velvet Underground - Pale Blue Eyes\", \"output\": \"Sometimes I feel so happy / Sometimes I feel so sad / Sometimes I feel so happy / But mostly you just make me mad\"},
    {\"instruction\": \"Depeche Mode - Enjoy the Silence\", \"output\": \"Words are very unnecessary / They can only do harm\"},
    {\"instruction\": \"The Prodigy - Firestarter\", \"output\": \"I'm the trouble starter, punkin' instigator / I'm the fear addicted, danger illustrated\"},
    {\"instruction\": \"AC/DC - Back in Black\", \"output\": \"I'm back in black / I hit the sack / I've been too long I'm glad to be back\"},
    {\"instruction\": \"Queen - Bohemian Rhapsody\", \"output\": \"Is this the real life? Is this just fantasy? / Caught in a landslide, no escape from reality\"},
    {\"instruction\": \"Linea Aspera - Malina\", \"output\": \"You are the ghost of my intentions / The hollow sound of my release\"}
]

with open('training_data.jsonl', 'a') as f:
    for line in lyrics:
        f.write(json.dumps(line) + '\\n')
