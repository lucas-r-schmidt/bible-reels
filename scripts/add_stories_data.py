import json

stories_data = {
  1: {
    "story": "Deus viu que Noé era um homem bom e obediente. Por isso, pediu que ele construísse uma enorme arca de madeira para salvar sua família e um casal de cada animal da Terra. Noé obedeceu a Deus com alegria! Quando a chuva parou, Deus colocou um lindo arco-íris no céu para lembrar de Sua promessa de amor.",
    "prayer": "Querido Deus, ajuda-me a obedecer à Tua voz com alegria, assim como Noé fez. Amém!"
  },
  2: {
    "story": "No começo de tudo, não havia nada além de escuridão. Então, com o poder da Sua palavra, Deus criou o sol brilhante para iluminar o dia e a lua com as estrelas para a noite. Ele fez as colinas verdes, as flores perfumadas e os mares. Deus olhou para tudo o que havia criado e viu que era muito bom!",
    "prayer": "Senhor, obrigado por criar um mundo tão lindo e cheio de cores para nós. Amém!"
  },
  3: {
    "story": "Deus preparou um jardim maravilhoso chamado Éden, cheio de árvores com frutos doces, riachos de águas limpas e animais dóceis que viviam em paz. O Jardim do Éden era um lugar de alegria, onde o homem e a natureza conversavam com o Criador todos os dias.",
    "prayer": "Pai do céu, ensina-me a cuidar com carinho da natureza e dos animais que Tu criaste. Amém!"
  },
  4: {
    "story": "Certa noite no deserto, Deus chamou Abraão para fora de sua tenda e disse: 'Olhe para o céu e tente contar as estrelas'. Eram tantas que ninguém conseguia contar! Deus prometeu que a família de Abraão seria tão numerosa quanto as estrelas do céu. Abraão confiou no Senhor com todo o seu coração.",
    "prayer": "Senhor, ajuda-me a confiar em Ti mesmo quando as coisas parecerem difíceis. Amém!"
  },
  5: {
    "story": "Para proteger seu bebê, a mãe de Moisés preparou um pequeno cesto de vime, colocou o menino dentro e deixou-o com carinho entre os juncos do Rio Nilo. Deus cuidou de cada detalhe: a filha do rei encontrou o bebê, cuidou dele com amor e ele cresceu para ser um grande líder.",
    "prayer": "Obrigado, Deus, porque o Senhor sempre cuida de mim e da minha família. Amém!"
  },
  6: {
    "story": "Enquanto cuidava das ovelhas no monte, Moisés viu algo impressionante: um arbusto em chamas que queimava sem que suas folhas se queimassem! Quando se aproximou, Deus falou com Moisés com voz amorosa e deu a ele a missão de libertar o Seu povo.",
    "prayer": "Pai querido, abre os meus ouvidos e o meu coração para escutar a Tua voz. Amém!"
  },
  7: {
    "story": "Diante do Mar Vermelho, o povo não tinha para onde ir. Mas Deus disse a Moisés: 'Levante o seu cajado sobre as águas'. Quando Moisés obedeceu, um vento forte abriu um caminho seco no meio do mar, com grandes muralhas de água de cada lado, e todos atravessaram em segurança!",
    "prayer": "Deus Todo-Poderoso, nada é impossível para Ti. Eu confio no Teu poder! Amém!"
  },
  8: {
    "story": "No alto do Monte Sinai, Deus entregou a Moisés duas tábuas de pedra com os Dez Mandamentos. Eram instruções cheias de amor para ensinar as pessoas a amar a Deus acima de tudo e a tratar o próximo com respeito, verdade e bondade.",
    "prayer": "Senhor, escreve as Tuas leis de amor no meu coração todos os dias. Amém!"
  },
  9: {
    "story": "A cidade de Jericó tinha muralhas de pedra muito altas e fortes. Josué e o povo marcharam ao redor da cidade por sete dias, tocando trombetas com fé. No sétimo dia, todos deram um grande grito de louvor e as muralhas caíram por terra pelo poder de Deus!",
    "prayer": "Deus forte, a minha vitória vem da fé e do louvor ao Teu Santo Nome. Amém!"
  },
  10: {
    "story": "O pequeno Samuel morava no templo e ajudava o sacerdote Eli. Uma noite, enquanto dormia, ele ouviu uma voz chamando seu nome. Com humildade e doçura, o menino respondeu: 'Fala, Senhor, porque o Teu servo ouve'. Deus ficou muito feliz com o coração obediente de Samuel.",
    "prayer": "Senhor, aqui estou! Ensina-me a ser obediente e atento à Tua Palavra. Amém!"
  },
  11: {
    "story": "Davi era um jovem pastor que cuidava das ovelhas de seu pai com grande dedicação. Nos campos floridos, ele tocava sua harpa e cantava canções de louvor a Deus. Ele escreveu o lindo Salmo que diz: 'O Senhor é o meu pastor; de nada terei falta'.",
    "prayer": "Jesus, Tu és o meu Bom Pastor. Sei que perto de Ti nunca me faltará nada. Amém!"
  },
  12: {
    "story": "Um gigante guerreiro chamado Golias desafiou todo o exército. Ninguém tinha coragem de enfrentá-lo, mas o jovem Davi confiou no Senhor. Com apenas uma funda de couro e algumas pedrinhas lisas, Davi venceu o gigante, provando que Deus é maior do que qualquer problema.",
    "prayer": "Pai do céu, dá-me coragem para vencer todos os meus medos com a Tua força. Amém!"
  },
  13: {
    "story": "Em uma época de muita seca, Deus mandou o profeta Elias descansar perto de um riacho calmo. Todos os dias, pela manhã e pela tarde, pássaros enviados por Deus traziam pãozinho e alimento para Elias. Deus nunca deixa faltar o sustento para quem confia Nele.",
    "prayer": "Obrigado, meu Deus, por cuidar de mim todos os dias e colocar alimento na minha mesa. Amém!"
  },
  14: {
    "story": "A jovem e doce Ester tornou-se rainha. Quando soube que seu povo estava em perigo, ela orou a Deus e teve muita coragem para falar com o rei com graça e sabedoria. Deus usou a coragem de Ester para salvar milhares de famílias.",
    "prayer": "Senhor, dá-me um coração corajoso e sábio para ajudar as pessoas ao meu redor. Amém!"
  },
  15: {
    "story": "Daniel amava tanto a Deus que orava três vezes ao dia junto à janela. Homens invejosos fizeram com que ele fosse jogado em uma cova cheia de leões famintos. Mas Deus enviou o Seu anjo, que fechou a boca dos leões, e Daniel dormiu em paz a noite toda!",
    "prayer": "Pai celestial, obrigado pelos Teus anjos que acampam ao meu redor e me protegem. Amém!"
  },
  16: {
    "story": "Sadraque, Mesaque e Abednego se recusaram a adorar uma estátua de ouro, porque só adoravam o Deus verdadeiro. Por isso, foram jogados em uma fornalha ardente. Mas Deus estava com eles no meio do fogo! Nem um fio de cabelo deles se queimou, e todos viram o milagre.",
    "prayer": "Senhor, quero ser fiel a Ti em todos os momentos da minha vida. Amém!"
  },
  17: {
    "story": "Jonas tentou fugir em um navio, mas uma grande tempestade aconteceu. Jonas caiu no mar e Deus enviou um grande peixe para resgatá-lo. Dentro do peixe, Jonas orou com sinceridade. Três dias depois, o peixe deixou Jonas com segurança na praia para que ele cumprisse sua missão.",
    "prayer": "Deus de amor, perdoa os meus erros e ajuda-me sempre a fazer o que é certo. Amém!"
  },
  18: {
    "story": "Em uma humilde casinha na cidade de Nazaré, o brilhante anjo Gabriel apareceu para Maria e disse: 'Alegre-se! Você foi escolhida por Deus para ser a mãe do Salvador Jesus'. Com um coração humilde e cheio de fé, Maria respondeu com amor ao chamado do Senhor.",
    "prayer": "Pai amado, que o meu coração sempre diga 'sim' para a Tua vontade. Amém!"
  },
  19: {
    "story": "Em uma noite iluminada por estrelas na cidade de Belém, nasceu o Menino Jesus! Não havia vagas nas hospedarias, então Ele nasceu em um estábulo simples e foi colocado em uma manjedoura de palha, cercado pelo carinho de Maria, José e animais dóceis. Nasceu o Salvador do mundo!",
    "prayer": "Obrigado, Jesus, por nascer e trazer tanta luz, esperança e paz para o mundo! Amém!"
  },
  20: {
    "story": "Três sábios reis do oriente viram uma estrela especial brilhando no céu e sabiam que ela anunciava o nascimento de um Rei Santo. Eles viajaram de camelo pelo deserto seguindo a estrela até encontrarem Jesus, adorando-O e oferecendo presentes de ouro, incenso e mirra.",
    "prayer": "Senhor Jesus, o melhor presente que eu posso Te oferecer é o meu coração. Amém!"
  },
  21: {
    "story": "Quando Jesus cresceu, Ele foi até o Rio Jordão para ser batizado por João Batista. Assim que Jesus saiu da água, o céu se abriu, o Espírito de Deus desceu como uma linda pomba branca e ouviu-se uma voz do céu dizendo: 'Este é o meu Filho amado, que me dá muita alegria!'.",
    "prayer": "Querido Deus, ajuda-me a viver de uma maneira que traga alegria ao Teu coração. Amém!"
  },
  22: {
    "story": "Os discípulos pescaram a noite inteira e não conseguiram pegar nenhum peixe. Jesus disse a Pedro: 'Vá para as águas mais profundas e lancem as redes novamente'. Eles confiaram na palavra de Jesus e as redes vieram tão cheias de peixes que os barcos quase não aguentavam!",
    "prayer": "Jesus, quando eu sigo as Tuas palavras, a minha vida se enche de bênçãos! Amém!"
  },
  23: {
    "story": "Jesus e Seus amigos estavam em um barco quando ventos fortes e ondas gigantes começaram a balançar o barco. Os discípulos estavam assustados, mas Jesus se levantou na proa e ordenou ao vento e ao mar: 'Aquietem-se!'. Imediatamente houve uma grande paz e calmaria.",
    "prayer": "Jesus, quando eu sentir medo das tempestades da vida, acalma o meu coração. Amém!"
  },
  24: {
    "story": "Uma grande multidão estava ouvindo Jesus e todos tinham fome. Um garotinho generoso ofereceu o seu lanche: apenas cinco pães e dois peixinhos. Jesus deu graças a Deus e multiplicou o alimento! Todos comeram até ficarem satisfeitos e ainda sobraram doze cestos cheios.",
    "prayer": "Senhor, ensina-me a ser generoso e a compartilhar o que tenho com alegria. Amém!"
  },
  25: {
    "story": "Tarde da noite, enquanto os discípulos navegavam, eles viram Jesus caminhando sobre a água do mar! Pedro pediu para ir até Ele e começou a andar sobre as águas também. Quando Pedro teve medo, Jesus estendeu Sua mão forte na mesma hora e o segurou com muito carinho.",
    "prayer": "Jesus, segura a minha mão todos os dias e não me deixes cair. Amém!"
  },
  26: {
    "story": "Jesus contou a história de um viajante que foi machucado na estrada. Duas pessoas passaram e não ajudaram. Mas um homem bondoso, o Bom Samaritano, parou, cuidou das feridas do viajante e levou-o para uma hospedaria. Jesus ensinou: 'Ame o seu próximo como a você mesmo'.",
    "prayer": "Pai do céu, ensina-me a estender as mãos e ajudar quem estiver precisando de amor. Amém!"
  },
  27: {
    "story": "Um pastor tinha cem ovelhas fofas. Ao contar o rebanho, percebeu que uma havia se perdido. Ele deixou as noventa e nove em segurança e foi procurar a ovelhinha perdida até encontrá-la! Ele a colocou alegremente nos ombros e comemorou com os amigos. Assim é o amor de Jesus por você!",
    "prayer": "Jesus, obrigado por nunca me deixar sozinho e por sempre cuidar de mim. Amém!"
  },
  28: {
    "story": "Um filho viajou para longe e gastou tudo o que tinha. Com fome e triste, decidiu voltar para casa e pedir perdão ao pai. De longe, o pai o avistou, correu com os braços abertos, abraçou-o e fez uma grande festa! Essa história mostra como Deus nos ama e nos acolhe com perdão.",
    "prayer": "Obrigado, meu Pai, pelo Teu perdão infinito e pelo Teu abraço acolhedor. Amém!"
  },
  29: {
    "story": "Muitas mães levavam seus filhos pequenos para perto de Jesus, mas alguns achavam que as crianças incomodavam. Jesus com um lindo sorriso disse: 'Deixem vir a mim os pequeninos e não os impeçam, pois deles é o Reino de Deus'. Jesus abraçou e abençoou cada uma delas.",
    "prayer": "Jesus, obrigado por amar as crianças e por ter um carinho tão especial por mim! Amém!"
  },
  30: {
    "story": "Zaqueu era um homem de baixa estatura que queria muito ver Jesus. Como havia muita gente, ele subiu em uma árvore bem alta. Quando Jesus passou por ali, olhou para cima, sorriu e disse: 'Zaqueu, desça depressa, pois hoje vou jantar na sua casa!'. Aquele encontro mudou o coração de Zaqueu para sempre.",
    "prayer": "Senhor Jesus, entra na minha casa e no meu coração todos os dias. Amém!"
  },
  31: {
    "story": "Jesus entrou na cidade de Jerusalém montado em um jumentinho dócil. Uma grande multidão de famílias e crianças alegres espalhou mantos coloridos e ramos de palmeira pelo caminho, cantando com entusiasmo: 'Hosana! Bendito é o Rei que vem em nome do Senhor!'.",
    "prayer": "Jesus, eu louvo o Teu Santo Nome e Te reconheço como o meu Rei e Salvador! Amém!"
  },
  32: {
    "story": "Na noite antes da Páscoa, Jesus se reuniu com Seus amigos mais próximos para uma ceia especial. Ele partiu o pão e compartilhou o fruto da videira, ensinando sobre o amor, a amizade verdadeira e a importância de lembrarmos sempre do Seu sacrifício por nós.",
    "prayer": "Jesus, obrigado por Teu imenso amor que nos uniu como uma grande família. Amém!"
  },
  33: {
    "story": "No domingo bem cedo, algumas mulheres foram ao túmulo onde Jesus havia sido sepultado, mas a enorme pedra da entrada havia sido rolada! Um anjo brilhante com vestes de luz disse com alegria: 'Não tenham medo! Jesus não está aqui, Ele ressuscitou!'. Foi a notícia mais feliz da história!",
    "prayer": "Glória a Deus! Jesus venceu a morte e vive para sempre no meu coração! Amém!"
  },
  34: {
    "story": "Os discípulos estavam reunidos em uma sala com as portas trancadas, quando de repente Jesus ressurreto apareceu no meio deles e disse com ternura: 'A paz esteja com vocês!'. Ele mostrou que estava vivo e soprou sobre eles o Espírito Santo, enchendo todos de fé e esperança.",
    "prayer": "Senhor Jesus, que a Tua paz maravilhosa encha a minha mente e o meu coração. Amém!"
  },
  35: {
    "story": "Antes de subir aos céus em uma nuvem de glória, Jesus reuniu Seus seguidores e disse: 'Vão por todo o mundo e falem do Meu amor a todas as pessoas. E lembrem-se: Eu estou com vocês todos os dias, até o fim dos tempos!'. Jesus nos convida a sermos mensageiros do bem e da luz.",
    "prayer": "Jesus, ajuda-me a ser uma luz no mundo e a espalhar o Teu amor por onde eu for. Amém!"
  }
}

# Atualizar scenes_vol1.json
with open("data/coloring_book/scenes_vol1.json", "r", encoding="utf-8") as f:
    scenes = json.load(f)

for sc in scenes:
    sid = sc["id"]
    if sid in stories_data:
        sc["story"] = stories_data[sid]["story"]
        sc["prayer"] = stories_data[sid]["prayer"]

with open("data/coloring_book/scenes_vol1.json", "w", encoding="utf-8") as f:
    json.dump(scenes, f, ensure_ascii=False, indent=2)

print("scenes_vol1.json atualizado com as 35 histórias e orações!")
