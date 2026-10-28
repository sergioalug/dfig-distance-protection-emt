"""Creates and runs the review cells in the same interpreter, without a Jupyter server."""
from pathlib import Path
import argparse,base64,contextlib,io
import nbformat


def main():
    ap=argparse.ArgumentParser();ap.add_argument('out',type=Path);a=ap.parse_args()
    cells=[nbformat.v4.new_markdown_cell('''# Zone 3 review: three networks and instrumented relay

This notebook uses only the reprocessing with a complete manifest. **The expiry of a Zone 3 element is not the first global trip order.** `bounded` and `instant` are diagnostic sensitivities, not validated improvements. Fault-loop selection still uses the true label.

Pairs where both simulations are stable are kept separately. The original data and the PowerFactory model were not modified.'''),
        nbformat.v4.new_code_cell(f'''from pathlib import Path
import json
import pandas as pd
ROOT = Path({str(a.out)!r})
manifest = json.loads((ROOT / "manifiesto.json").read_text())
checks = json.loads((ROOT / "comprobacion.json").read_text())
assert manifest["status"] == "complete"
print("Cases per network:", manifest["cases"])
print("Element rows:", manifest["rows"])
print("Parity outside rounding:", checks["outside_rounding"])
print("Missing historical records:", checks["missing_old"])'''),
        nbformat.v4.new_markdown_cell('## Backup during the fault: DR2′9\nPaired F2/F7 counts, geometrically Zone 3, without PSB. Changing `rele` or `psb` explores the other terminals and the blocking.'),
        nbformat.v4.new_code_cell('''T = pd.read_csv(ROOT / "comparacion_z3.csv")
selected = T[(T.rele == "DR2'9") & (T.psb == "plain") & ~T.solo_ambos_estables]
display(selected[["red", "mode", "timer", "pares", "DFIG", "SYNC_EQ", "discordantes"]])'''),
        nbformat.v4.new_markdown_cell('## Only pairs with both members stable\nPer-loop timing is shown. Do not add the 14 relays as independent physical observations.'),
        nbformat.v4.new_code_cell('''stable = T[(T.rele == "DR2'9") & (T.psb == "plain") & T.solo_ambos_estables & (T.timer == "loop")]
display(stable[["red", "mode", "pares", "DFIG", "SYNC_EQ", "discordantes"]])'''),
        nbformat.v4.new_markdown_cell('## Security in the F3 swing window\nThese counts are case-relay pairs. The initiating fault and the guard after clearing are excluded.'),
        nbformat.v4.new_code_cell('''S = pd.read_csv(ROOT / "seguridad_z3_por_ventana.csv")
display(S[(S.familia == "F3_OSCILACION") & (S.ventana == "osc") & S.variante.isin(["DFIG", "SYNC_EQ"])])'''),
        nbformat.v4.new_markdown_cell('## Signals, direction, timer and complex K\nExample: BC fault at 50% of L8–9, BASE grid, 11 m/s. The comparison changes the direction policy on the same signals. The infeed residual corresponds only to this example.'),
        nbformat.v4.new_code_cell('''from IPython.display import Image
display(Image(filename=str(ROOT.parent / "diagnostico_trayectoria.png")))
display(pd.read_csv(ROOT.parent / "residual_infeed_ejemplo.csv"))'''),
        nbformat.v4.new_markdown_cell('## Files for further detail\n`elementos.csv.gz` keeps results per zone/window; `primera_orden_global.csv.gz` contains the separate arbitration; `pares_z3.csv.gz` keeps the pairs; `huellas_entradas.csv` and `codigo/` allow the run to be reproduced. See `RESULTADOS.md` for scope and limitations.')]
    env={};number=0
    for cell in cells:
        if cell.cell_type!='code':continue
        number+=1;outputs=[]
        def display(value):
            if hasattr(value,'_repr_png_'):
                value=value._repr_png_()
                if isinstance(value,tuple):value=value[0]
                data={'image/png':base64.b64encode(value).decode() if isinstance(value,bytes) else value}
            elif hasattr(value,'to_html'):
                data={'text/html':value.to_html(index=False),'text/plain':value.to_string(index=False)}
            else:data={'text/plain':str(value)}
            outputs.append(nbformat.v4.new_output('display_data',data=data))
        env['display']=display;stream=io.StringIO()
        with contextlib.redirect_stdout(stream):exec(cell.source,env)
        if stream.getvalue():outputs.insert(0,nbformat.v4.new_output('stream',name='stdout',text=stream.getvalue()))
        cell.outputs=outputs;cell.execution_count=number
    nb=nbformat.v4.new_notebook(cells=cells,metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python'}})
    path=a.out/'Revision_Z3_instrumentada.ipynb';nbformat.write(nb,path);print(path)


if __name__=='__main__':main()
