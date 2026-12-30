# -*- coding: utf-8 -*-
"""
Comunicação com o CLP (CompactLogix) usando o pylogix, mais um simulador
para testar a aplicação sem a planta.

Compatível com Python 3.8.
"""
import queue
import threading
import time

try:
    from pylogix import PLC
except ImportError:  # sem o pylogix só dá pra usar o modo simulado
    PLC = None

# ---------------------------------------------------------------------------
# Tags do CLP (escopo Controller). Precisam existir no programa em ST.
# ---------------------------------------------------------------------------
TAG_ETAPA = "ETAPA"          # DINT  - etapa atual (0 a 43)
TAG_POSICAO = "POSICAO"      # DINT  - próxima posição de armazenamento (1 a 3)
TAG_PECAS = "PECAS"          # DINT  - peças armazenadas
TAG_LIGA = "CMD_LIGA"        # BOOL  - pulso: inicia UM ciclo (o CLP zera sozinho)
TAG_PARADA = "CMD_PARADA"    # BOOL  - pulso: parada imediata (o CLP zera sozinho)
TAG_ZERA = "CMD_ZERA"        # BOOL  - pulso: zera o contador (o CLP zera sozinho)

TAGS_LEITURA = [TAG_ETAPA, TAG_POSICAO, TAG_PECAS, TAG_LIGA]

ULTIMA_ETAPA = 43

DESCRICAO_ETAPAS = {
    0: "Aguardando partida (B7 ou LIGAR)",
    1: "Rotativo vai para a plataforma",
    2: "Magazine avança",
    3: "Rotativo vai para o magazine",
    4: "Liga o vácuo",
    5: "Rotativo vai para a plataforma",
    6: "Magazine recua",
    7: "Desliga o vácuo",
    8: "Sopra ar para soltar a peça",
    9: "Desliga o ar",
    10: "Rotativo vai para o magazine",
    11: "Plataforma sobe",
    12: "Liga o colchão de ar",
    13: "Pistão avança",
    14: "Aguardando o pistão recuar",
    15: "Colchão de ar ligado (3 s)",
    16: "Desliga o colchão de ar",
    17: "Plataforma desce",
    18: "Aguardando peça na mesa (B20)",
    19: "Mesa girando (saindo da posição)",
    20: "Mesa girando (chegando na furação)",
    21: "Furadeira descendo",
    22: "Furando",
    23: "Furadeira subindo",
    24: "Mesa girando para o teste de furo",
    25: "Mesa chegando no teste de furo",
    26: "Cilindro de teste descendo",
    27: "Cilindro de teste subindo",
    28: "Mesa girando para o armazenamento",
    29: "Mesa chegando no armazenamento",
    30: "Fuso voltando para a entrada",
    31: "Atuador rotativo vai até a mesa",
    32: "Liga o vácuo do rotativo",
    33: "Rotativo levando a peça",
    34: "Solta o vácuo",
    35: "Cilindro vertical descendo",
    36: "Liga o vácuo do armazenamento",
    37: "Cilindro vertical subindo",
    38: "Fuso levando a peça à posição",
    39: "Cilindro vertical descendo",
    40: "Solta a peça",
    41: "Cilindro vertical subindo",
    42: "Fuso voltando para a entrada",
    43: "Aguardando B20 = 0",
}


def descricao_etapa(etapa):
    return DESCRICAO_ETAPAS.get(etapa, "Etapa desconhecida")


def estado_maquina(etapa, liga=False):
    """Texto curto com o estado geral da máquina."""
    if etapa != 0:
        return "EM CICLO"
    if liga:
        return "INICIANDO"
    return "PARADA (aguardando partida)"


# ---------------------------------------------------------------------------
# Simulador (mesma interface do pylogix.PLC que usamos aqui)
# ---------------------------------------------------------------------------
class _Resposta(object):
    def __init__(self, tag, valor, status="Success"):
        self.TagName = tag
        self.Value = valor
        self.Status = status


class CLPSimulado(object):
    """Imita o ST: LIGAR roda UM ciclo e para na etapa 0."""

    def __init__(self, segundos_por_etapa=0.6):
        self.IPAddress = "simulado"
        self.ProcessorSlot = 0
        self.SocketTimeout = 1.0
        self.segundos_por_etapa = segundos_por_etapa
        self.etapa = 0
        self.posicao = 1
        self.pecas = 0
        self.liga = False
        self._t = time.monotonic()
        self._lock = threading.Lock()

    def passo(self):
        """Avança uma etapa (igual a um scan em que a condição da etapa foi satisfeita)."""
        if self.etapa == 0:
            if self.liga:
                self.liga = False
                self.etapa = 1
            return
        if self.etapa == 41:
            self.pecas += 1
            self.posicao += 1
            if self.posicao > 3:
                self.posicao = 1
        self.etapa += 1
        if self.etapa > ULTIMA_ETAPA:
            self.etapa = 0

    def _atualizar(self):
        agora = time.monotonic()
        while agora - self._t >= self.segundos_por_etapa:
            self._t += self.segundos_por_etapa
            self.passo()

    def Read(self, tags):
        with self._lock:
            self._atualizar()
            valores = {
                TAG_ETAPA: self.etapa,
                TAG_POSICAO: self.posicao,
                TAG_PECAS: self.pecas,
                TAG_LIGA: self.liga,
            }
            if isinstance(tags, (list, tuple)):
                return [_Resposta(t, valores.get(t)) for t in tags]
            return _Resposta(tags, valores.get(tags))

    def Write(self, tag, valor=None, datatype=None):
        with self._lock:
            if tag == TAG_LIGA:
                self.liga = bool(valor) and self.etapa == 0
            elif tag == TAG_PARADA:
                if valor:
                    self.liga = False
                    self.etapa = 0
            elif tag == TAG_ZERA:
                if valor:
                    self.pecas = 0
            else:
                return _Resposta(tag, None, "Path destination unknown")
            return _Resposta(tag, valor)

    def Close(self):
        pass


# ---------------------------------------------------------------------------
# Cliente: uma thread lê as tags em loop e executa os comandos da fila
# ---------------------------------------------------------------------------
class ErroCLP(Exception):
    pass


class ClienteCLP(object):
    """
    Eventos entregues em self.eventos (queue.Queue), sempre tuplas (tipo, dado):
      ("dados", {tag: valor})   leitura nova
      ("erro", "mensagem")      falha de comunicação (tenta de novo sozinho)
      ("log", "mensagem")       informação pra mostrar no log
    """

    def __init__(self, ip, slot=0, simulado=False, intervalo=0.5):
        self.ip = ip
        self.slot = slot
        self.simulado = simulado
        self.intervalo = intervalo
        self.eventos = queue.Queue()
        self._comandos = queue.Queue()
        self._parar = threading.Event()
        self._thread = None

    def iniciar(self):
        self._parar.clear()
        self._thread = threading.Thread(target=self._loop, name="clp", daemon=True)
        self._thread.start()

    def parar(self):
        self._parar.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)

    def enviar(self, tag, valor):
        """Coloca uma escrita na fila (executada pela thread de comunicação)."""
        self._comandos.put((tag, valor))

    # -- internos ----------------------------------------------------------
    def _novo_plc(self):
        if self.simulado:
            return CLPSimulado()
        if PLC is None:
            raise ErroCLP("pylogix não encontrado (a pasta 'pylogix' precisa estar junto do app)")
        comm = PLC()
        comm.IPAddress = self.ip
        comm.ProcessorSlot = self.slot
        comm.SocketTimeout = 2.0
        return comm

    def _executar_comandos(self, comm):
        while True:
            try:
                tag, valor = self._comandos.get_nowait()
            except queue.Empty:
                return
            r = comm.Write(tag, valor)
            if r.Status == "Success":
                self.eventos.put(("log", "Comando enviado: %s = %s" % (tag, valor)))
            else:
                # tag inexistente ou sem permissão: não derruba a conexão
                self.eventos.put(("log", "ERRO ao escrever %s: %s" % (tag, r.Status)))

    def _ler(self, comm):
        dados = {}
        for r in comm.Read(TAGS_LEITURA):
            if r.Status != "Success":
                raise ErroCLP("Falha ao ler %s: %s" % (r.TagName, r.Status))
            dados[r.TagName] = r.Value
        return dados

    def _loop(self):
        comm = None
        try:
            while not self._parar.is_set():
                try:
                    if comm is None:
                        comm = self._novo_plc()
                    self._executar_comandos(comm)
                    self.eventos.put(("dados", self._ler(comm)))
                    espera = self.intervalo
                except Exception as e:  # rede caiu, IP errado, tag inexistente...
                    self.eventos.put(("erro", str(e)))
                    if comm is not None:
                        try:
                            comm.Close()
                        except Exception:
                            pass
                        comm = None
                    espera = 2.0
                self._parar.wait(espera)
        finally:
            if comm is not None:
                try:
                    comm.Close()
                except Exception:
                    pass
