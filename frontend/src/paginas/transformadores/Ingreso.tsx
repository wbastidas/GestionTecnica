// Wizard de ingreso a bodega (ficha técnica completa + foto de placa). La recepción la aprueba otra persona.
import { Bar, Button, DynamicPage, DynamicPageTitle, Input, Label, MessageStrip, Option, Select, TextArea, Title, Wizard, WizardStep } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { MensajeError, useAviso } from '../../componentes/Comunes';
import Fotos, { aRefs, type FotoTomada } from '../../componentes/Fotos';
import { post } from '../../lib/api';
import { uuid } from '../../lib/formato';

const POTENCIAS = [5, 10, 15, 25, 37.5, 50, 75, 100, 112.5, 150, 167, 225, 250, 300, 500];

export default function Ingreso() {
  const nav = useNavigate();
  const aviso = useAviso();
  const [paso, setPaso] = useState(1);
  const [clave] = useState(uuid());
  const [f, setF] = useState<any>({ fases: 1, tipo: 'CONVENCIONAL', potencia_kva: 25, tension_primaria_v: 13800, tension_secundaria_v: '120/240' });
  const [g, setG] = useState<any>({ bodega: 'Bodega Milagro', origen: 'COMPRA', documento: '', observacion: '' });
  const [fotos, setFotos] = useState<FotoTomada[]>([]);
  const [error, setError] = useState<Error | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const c = (k: string, num = false) => (e: any) => setF({ ...f, [k]: num ? (e.target.value === '' ? undefined : Number(e.target.value)) : e.target.value });

  const guardar = async () => {
    setOcupado(true);
    setError(null);
    try {
      const ficha = Object.fromEntries(Object.entries(f).filter(([, v]) => v !== '' && v !== undefined));
      const t = await post('/transformadores/ingreso', { client_uuid: clave, ficha, ...g, documento: g.documento || undefined, observacion: g.observacion || undefined, fotos: aRefs(fotos) });
      aviso('Ingreso registrado. Pendiente de recepción conforme por otro usuario de bodega.');
      nav(`/transformadores/${t.id}`);
    } catch (e) {
      setError(e as Error);
    } finally {
      setOcupado(false);
    }
  };

  const campo = (k: string, et: string, req = false, num = false) => (
    <div className="campo"><Label required={req}>{et}</Label><Input type={num ? 'Number' : 'Text'} value={f[k] ?? ''} onInput={c(k, num)} /></div>
  );

  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Ingreso de transformador a bodega</Title>} />}
      footerArea={paso === 3 ? <Bar design="FloatingFooter" endContent={<Button design="Emphasized" disabled={ocupado} onClick={guardar}>Registrar ingreso</Button>} /> : undefined}>
      <Wizard onStepChange={(e: any) => setPaso(Number(e.detail.step.dataset.paso))}>
        <WizardStep titleText="Datos de placa" icon="product" selected={paso === 1} data-paso="1">
          <div className="formulario">
            {campo('serie', 'Número de serie de fábrica', true)}
            {campo('placa', 'Placa')}
            {campo('fabricante', 'Fabricante')}
            {campo('anio_fabricacion', 'Año de fabricación', false, true)}
            {campo('codigo_patrimonial', 'Código patrimonial')}
            <div className="campo"><Label required>Potencia (kVA)</Label>
              <Select onChange={(e: any) => setF({ ...f, potencia_kva: Number(e.detail.selectedOption.value) })}>
                {POTENCIAS.map((p) => <Option key={p} value={String(p)} selected={f.potencia_kva === p}>{p}</Option>)}</Select></div>
            <div className="campo"><Label required>Fases</Label>
              <Select onChange={(e: any) => setF({ ...f, fases: Number(e.detail.selectedOption.value) })}>
                <Option value="1" selected={f.fases === 1}>Monofásico</Option><Option value="3" selected={f.fases === 3}>Trifásico</Option></Select></div>
            <div className="campo"><Label required>Tipo</Label>
              <Select onChange={(e: any) => setF({ ...f, tipo: e.detail.selectedOption.value })}>
                {['CONVENCIONAL', 'AUTOPROTEGIDO', 'PADMOUNTED', 'POTENCIA'].map((x) => <Option key={x} value={x} selected={f.tipo === x}>{x}</Option>)}</Select></div>
          </div>
          <Button design="Emphasized" style={{ marginTop: 12 }} disabled={!f.serie} onClick={() => setPaso(2)}>Siguiente</Button>
        </WizardStep>
        <WizardStep titleText="Datos técnicos y aceite" icon="lab" selected={paso === 2} disabled={!f.serie} data-paso="2">
          <div className="formulario">
            {campo('tension_primaria_v', 'Tensión primaria (V)', false, true)}
            {campo('tension_secundaria_v', 'Tensión secundaria')}
            {campo('grupo_conexion', 'Grupo de conexión')}
            {campo('impedancia_pct', 'Impedancia (%)', false, true)}
            {campo('taps', 'Taps')}
            {campo('perdidas_vacio_w', 'Pérdidas en vacío (W)', false, true)}
            {campo('perdidas_carga_w', 'Pérdidas con carga (W)', false, true)}
            {campo('aceite_tipo', 'Tipo de aceite')}
            {campo('aceite_volumen_l', 'Volumen de aceite (L)', false, true)}
            {campo('aceite_rigidez_kv', 'Rigidez dieléctrica (kV)', false, true)}
            {campo('pcb_certificado', 'Certificado libre de PCB')}
            {campo('pcb_ppm', 'PCB (ppm)', false, true)}
          </div>
          <Button design="Emphasized" style={{ marginTop: 12 }} onClick={() => setPaso(3)}>Siguiente</Button>
        </WizardStep>
        <WizardStep titleText="Origen y foto de placa" icon="camera" selected={paso === 3} disabled={!f.serie} data-paso="3">
          <div className="formulario">
            <div className="campo"><Label required>Bodega</Label><Input value={g.bodega} onInput={(e: any) => setG({ ...g, bodega: e.target.value })} /></div>
            <div className="campo"><Label required>Origen</Label>
              <Select onChange={(e: any) => setG({ ...g, origen: e.detail.selectedOption.value })}>
                {['COMPRA', 'DEVOLUCION', 'TRASPASO', 'RECUPERADO'].map((x) => <Option key={x} value={x}>{x}</Option>)}</Select></div>
            <div className="campo"><Label>Documento (orden de compra, acta)</Label><Input value={g.documento} onInput={(e: any) => setG({ ...g, documento: e.target.value })} /></div>
            <div className="campo ancho"><Label>Observación</Label><TextArea value={g.observacion} onInput={(e: any) => setG({ ...g, observacion: e.target.value })} /></div>
            <div className="campo ancho"><Label required>Foto de la placa</Label><Fotos valor={fotos} alCambiar={setFotos} tipos={['PLACA', 'OTRA']} /></div>
          </div>
          <MessageStrip hideCloseButton style={{ marginTop: 8 }}>Segregación de funciones: la recepción conforme debe aprobarla otro usuario.</MessageStrip>
          <MensajeError error={error} />
        </WizardStep>
      </Wizard>
    </DynamicPage>
  );
}
