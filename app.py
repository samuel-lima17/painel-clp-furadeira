# -*- coding: utf-8 -*-
"""
Monitoramento e comando da planta (CLP CompactLogix) - Python 3.8 + Tkinter + pylogix.

Uso:
    python app.py                  # conecta no CLP real (digite o IP na tela)
    python app.py --simulado       # roda sem a planta, só pra testar a tela
    python app.py --ip 192.168.0.10 --slot 0
"""
import argparse
import datetime
import time
import tkinter as tk
from tkinter import messagebox, ttk

import clp

COR_OK = "#1e8449"
COR_ERRO = "#c0392b"
COR_ALERTA = "#d68910"
COR_NEUTRO = "#7f8c8d"

FONTE = "Segoe UI"


def formatar_segundos(valor):
    return ("%.1f s" % valor).replace(".", ",")


class App(object):
    def __init__(self, raiz, ip, slot, simulado):
        self.raiz = raiz
        self.cliente = None
        self.conectado = False
        self.ultimo_pecas = None
        self.t_ultima_peca = None
        self.tempo_ciclo = None
        self.ultimo_erro = None

        raiz.title("Monitoramento da Planta - CLP")
        raiz.minsize(720, 640)
        raiz.protocol("WM_DELETE_WINDOW", self.fechar)

        self.var_ip = tk.StringVar(value=ip)
        self.var_slot = tk.StringVar(value=str(slot))
        self.var_simulado = tk.BooleanVar(value=simulado)
        self.var_pecas = tk.StringVar(value="-")
        self.var_posicao = tk.StringVar(value="-")
        self.var_ciclo = tk.StringVar(value="-")
        self.var_ritmo = tk.StringVar(value="-")
        self.var_estado = tk.StringVar(value="SEM CONEXÃO")
        self.var_etapa = tk.StringVar(value="-")

        self._montar_conexao()
        self._montar_producao()
        self._montar_estado()
        self._montar_comandos()
        self._montar_log()
        self._habilitar_comandos(False)

        self.raiz.after(150, self._tick)

    # ------------------------------------------------------------------ tela
    def _montar_conexao(self):
        f = ttk.LabelFrame(self.raiz, text=" Conexão ")
        f.pack(fill="x", padx=12, pady=(12, 6))

        ttk.Label(f, text="IP do CLP:").grid(row=0, column=0, padx=(10, 4), pady=10)
        self.ent_ip = ttk.Entry(f, textvariable=self.var_ip, width=16)
        self.ent_ip.grid(row=0, column=1)

        ttk.Label(f, text="Slot:").grid(row=0, column=2, padx=(12, 4))
        self.ent_slot = tk.Spinbox(f, from_=0, to=16, width=3, textvariable=self.var_slot)
        self.ent_slot.grid(row=0, column=3)

        self.chk_sim = ttk.Checkbutton(f, text="Modo simulado", variable=self.var_simulado)
        self.chk_sim.grid(row=0, column=4, padx=14)

        self.btn_conectar = ttk.Button(f, text="Conectar", width=14, command=self.alternar_conexao)
        self.btn_conectar.grid(row=0, column=5, padx=4)

        self.lbl_status = tk.Label(f, text="● Desconectado", fg=COR_NEUTRO, font=(FONTE, 10, "bold"))
        self.lbl_status.grid(row=0, column=6, padx=14)

    def _montar_producao(self):
        f = ttk.LabelFrame(self.raiz, text=" Produção ")
        f.pack(fill="x", padx=12, pady=6)

        esq = ttk.Frame(f)
        esq.pack(side="left", padx=24, pady=8)
        tk.Label(esq, textvariable=self.var_pecas, font=(FONTE, 54, "bold"), fg=COR_OK).pack()
        ttk.Label(esq, text="peças armazenadas").pack()

        dir_ = ttk.Frame(f)
        dir_.pack(side="left", padx=30)
        linhas = (
            ("Próxima posição:", self.var_posicao),
            ("Último ciclo:", self.var_ciclo),
            ("Ritmo:", self.var_ritmo),
        )
        for i, (rotulo, var) in enumerate(linhas):
            ttk.Label(dir_, text=rotulo).grid(row=i, column=0, sticky="e", padx=(0, 8), pady=3)
            tk.Label(dir_, textvariable=var, font=(FONTE, 12, "bold")).grid(row=i, column=1, sticky="w")

    def _montar_estado(self):
        f = ttk.LabelFrame(self.raiz, text=" Estado da máquina ")
        f.pack(fill="x", padx=12, pady=6)

        self.lbl_estado = tk.Label(f, textvariable=self.var_estado, font=(FONTE, 18, "bold"), fg=COR_NEUTRO)
        self.lbl_estado.pack(pady=(8, 2))
        ttk.Label(f, textvariable=self.var_etapa).pack()
        self.barra = ttk.Progressbar(f, maximum=clp.ULTIMA_ETAPA, length=640)
        self.barra.pack(padx=14, pady=(6, 12))

    def _montar_comandos(self):
        f = ttk.LabelFrame(self.raiz, text=" Comandos ")
        f.pack(fill="x", padx=12, pady=6)

        def botao(texto, cor, comando):
            b = tk.Button(f, text=texto, bg=cor, fg="white", activebackground=cor,
                          font=(FONTE, 10, "bold"), width=19, height=2, relief="raised",
                          command=comando)
            b.pack(side="left", padx=8, pady=10)
            return b

        self.botoes = [
            botao("LIGAR", "#27ae60", self.cmd_ligar),
            botao("DESLIGAR\n(parada imediata)", "#c0392b", self.cmd_parada),
            botao("ZERAR CONTADOR", "#7f8c8d", self.cmd_zerar),
        ]

    def _montar_log(self):
        f = ttk.LabelFrame(self.raiz, text=" Registro ")
        f.pack(fill="both", expand=True, padx=12, pady=(6, 12))

        self.txt = tk.Text(f, height=8, state="disabled", wrap="word", font=("Consolas", 9))
        sb = ttk.Scrollbar(f, orient="vertical", command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.txt.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=6)

    # ------------------------------------------------------------- utilidades
    def _log(self, mensagem):
        hora = datetime.datetime.now().strftime("%H:%M:%S")
        self.txt.configure(state="normal")
        self.txt.insert("end", "[%s] %s\n" % (hora, mensagem))
        linhas = int(self.txt.index("end-1c").split(".")[0])
        if linhas > 500:
            self.txt.delete("1.0", "%d.0" % (linhas - 500))
        self.txt.see("end")
        self.txt.configure(state="disabled")

    def _habilitar_comandos(self, ligado):
        for b in self.botoes:
            b.configure(state="normal" if ligado else "disabled")

    def _status(self, texto, cor):
        self.lbl_status.configure(text="● " + texto, fg=cor)

    def _limpar_leituras(self):
        self.var_pecas.set("-")
        self.var_posicao.set("-")
        self.var_ciclo.set("-")
        self.var_ritmo.set("-")
        self.var_etapa.set("-")
        self.var_estado.set("SEM CONEXÃO")
        self.lbl_estado.configure(fg=COR_NEUTRO)
        self.barra["value"] = 0

    # --------------------------------------------------------------- conexão
    def alternar_conexao(self):
        if self.cliente is None:
            self.conectar()
        else:
            self.desconectar()

    def conectar(self):
        ip = self.var_ip.get().strip()
        simulado = self.var_simulado.get()
        try:
            slot = int(self.var_slot.get())
        except ValueError:
            messagebox.showerror("Slot inválido", "O slot precisa ser um número (normalmente 0).")
            return
        if not ip and not simulado:
            messagebox.showerror("IP vazio", "Digite o IP do CLP ou marque o modo simulado.")
            return

        self.ultimo_pecas = None
        self.t_ultima_peca = None
        self.tempo_ciclo = None
        self.ultimo_erro = None
        self.cliente = clp.ClienteCLP(ip, slot, simulado)
        self.cliente.iniciar()

        for w in (self.ent_ip, self.ent_slot, self.chk_sim):
            w.configure(state="disabled")
        self.btn_conectar.configure(text="Desconectar")
        self._status("Conectando...", COR_ALERTA)
        self._log("Conectando em %s (slot %d)%s" % (
            "simulador" if simulado else ip, slot, " - modo simulado" if simulado else ""))

    def desconectar(self):
        if self.cliente is not None:
            self.cliente.parar()
            self.cliente = None
        self.conectado = False
        for w in (self.ent_ip, self.ent_slot, self.chk_sim):
            w.configure(state="normal")
        self.btn_conectar.configure(text="Conectar")
        self._status("Desconectado", COR_NEUTRO)
        self._habilitar_comandos(False)
        self._limpar_leituras()
        self._log("Desconectado")

    def fechar(self):
        if self.cliente is not None:
            self.cliente.parar()
        self.raiz.destroy()

    # ---------------------------------------------------------------- eventos
    def _tick(self):
        if self.cliente is not None:
            while True:
                try:
                    tipo, dado = self.cliente.eventos.get_nowait()
                except Exception:  # fila vazia
                    break
                if tipo == "dados":
                    self._on_dados(dado)
                elif tipo == "erro":
                    self._on_erro(dado)
                elif tipo == "log":
                    self._log(dado)
        self.raiz.after(150, self._tick)

    def _on_erro(self, mensagem):
        if self.conectado or mensagem != self.ultimo_erro:
            self._log("Sem comunicação: %s" % mensagem)
        self.ultimo_erro = mensagem
        self.conectado = False
        self._status("Sem comunicação", COR_ERRO)
        self._habilitar_comandos(False)
        self._limpar_leituras()

    def _on_dados(self, d):
        if not self.conectado:
            self.conectado = True
            self.ultimo_erro = None
            self._status("Conectado", COR_OK)
            self._habilitar_comandos(True)
            self._log("Comunicação OK")

        etapa = int(d[clp.TAG_ETAPA])
        liga = bool(d[clp.TAG_LIGA])
        pecas = int(d[clp.TAG_PECAS])

        self.var_posicao.set(str(int(d[clp.TAG_POSICAO])))
        self.var_pecas.set(str(pecas))
        self.var_etapa.set("Etapa %d de %d - %s" % (etapa, clp.ULTIMA_ETAPA, clp.descricao_etapa(etapa)))
        self.barra["value"] = etapa

        estado = clp.estado_maquina(etapa, liga)
        self.var_estado.set(estado)
        if etapa != 0:
            self.lbl_estado.configure(fg=COR_OK)
        else:
            self.lbl_estado.configure(fg=COR_NEUTRO)

        self._contar_peca(pecas)

    def _contar_peca(self, pecas):
        if self.ultimo_pecas is not None:
            if pecas > self.ultimo_pecas:
                agora = time.monotonic()
                if pecas - self.ultimo_pecas == 1 and self.t_ultima_peca is not None:
                    self.tempo_ciclo = agora - self.t_ultima_peca
                self.t_ultima_peca = agora
                self._log("Peça armazenada - total: %d" % pecas)
            elif pecas < self.ultimo_pecas:
                self.t_ultima_peca = None
                self.tempo_ciclo = None
                self._log("Contador zerado")
        self.ultimo_pecas = pecas

        if self.tempo_ciclo:
            self.var_ciclo.set(formatar_segundos(self.tempo_ciclo))
            self.var_ritmo.set(("%.1f peças/min" % (60.0 / self.tempo_ciclo)).replace(".", ","))
        else:
            self.var_ciclo.set("-")
            self.var_ritmo.set("-")

    # --------------------------------------------------------------- comandos
    def cmd_ligar(self):
        self.cliente.enviar(clp.TAG_LIGA, True)

    def cmd_parada(self):
        if messagebox.askyesno("Parada imediata",
                               "Desligar todas as saídas agora e voltar para a etapa 0?\n"
                               "A peça que estiver no meio do processo pode ficar fora de posição."):
            self.cliente.enviar(clp.TAG_PARADA, True)

    def cmd_zerar(self):
        if messagebox.askyesno("Zerar contador", "Zerar o contador de peças armazenadas?"):
            self.cliente.enviar(clp.TAG_ZERA, True)


def main():
    p = argparse.ArgumentParser(description="Monitoramento da planta (CLP)")
    p.add_argument("--ip", default="192.168.0.10", help="IP do CLP (padrão: 192.168.0.10)")
    p.add_argument("--slot", type=int, default=0, help="slot do processador (padrão: 0)")
    p.add_argument("--simulado", action="store_true", help="usa o simulador, sem CLP")
    args = p.parse_args()

    raiz = tk.Tk()
    App(raiz, args.ip, args.slot, args.simulado)
    raiz.mainloop()


if __name__ == "__main__":
    main()
