with open(r'..\src\main.cpp', 'r') as f:
    content = f.read()
content = content.replace(chr(92) + chr(34), chr(34))
content = content.replace(chr(96) + 'r' + chr(96) + 'n', '\n')
with open(r'..\src\main.cpp', 'w') as f:
    f.write(content)
