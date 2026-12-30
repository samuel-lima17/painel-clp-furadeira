# Painel de Monitoramento de CLP

Aplicação desktop em Python que monitora e comanda uma estação automática de furação controlada por um CLP CompactLogix. O painel lê as tags do controlador pela rede e mostra a produção e a etapa atual da máquina.

![Painel em modo simulado](painel.gif)

*Painel em modo simulado, com o tempo das etapas acelerado para a gravação.*

## Funcionalidades

- Contador de peças armazenadas, tempo entre peças e ritmo em peças por minuto
- Etapa atual da sequência (0 a 43), com descrição e barra de progresso
- Comandos para iniciar um ciclo, parar a máquina e zerar o contador
- Reconexão automática quando a comunicação cai
- Registro de eventos com horário
- Modo simulado, para testar sem o CLP

## Tecnologias

- **Python 3.8+** e **Tkinter**
- **[pylogix](https://github.com/dmroeder/pylogix)** para a comunicação com o CLP
- **CLP CompactLogix**

## Como rodar

Você precisa do Python com Tkinter, que já vem no instalador padrão do Windows.

```bash
git clone https://github.com/samuel-lima17/painel-clp-furadeira.git
cd painel-clp-furadeira
pip install -r requirements.txt
```

**Sem o CLP:**

```bash
python app.py --simulado
```

Na tela, clique em **Conectar** e depois em **LIGAR**.

**Com o CLP:**

```bash
python app.py --ip 192.168.0.10 --slot 0
```

Troque o IP e o slot pelos do seu controlador. O computador precisa estar na mesma rede.

> ⚠️ Fora do modo simulado, os botões acionam a máquina de verdade. Confira se a área está livre antes de ligar. O botão DESLIGAR depende da rede e **não substitui o botão de emergência físico**.

## Como funciona

1. Uma thread separada lê as tags do CLP a cada 0,5 s, sem travar a tela.
2. As leituras chegam à interface por uma fila de eventos.
3. Os comandos seguem por outra fila e são gravados no CLP pela mesma thread.
4. Se a comunicação falha, os botões são bloqueados e o programa tenta reconectar a cada 2 s.

O simulador tem a mesma interface da biblioteca real, então o restante do código funciona igual nos dois modos.

## Tags do CLP

As tags precisam existir no escopo do controlador:

| Tag | Tipo | Função |
|---|---|---|
| `ETAPA` | DINT | Etapa atual da sequência (0 a 43) |
| `POSICAO` | DINT | Próxima posição de armazenamento (1 a 3) |
| `PECAS` | DINT | Quantidade de peças armazenadas |
| `CMD_LIGA` | BOOL | Inicia um ciclo |
| `CMD_PARADA` | BOOL | Parada imediata |
| `CMD_ZERA` | BOOL | Zera o contador |

O CLP desliga sozinho as tags de comando depois de executá-las.

## Estrutura

```text
app.py                    interface gráfica
clp.py                    comunicação com o CLP e simulador
estacao_furadeiraok.ACD   programa do CLP
requirements.txt          dependências
```

## Autor

Samuel Siqueira Lima · [GitHub](https://github.com/samuel-lima17)
