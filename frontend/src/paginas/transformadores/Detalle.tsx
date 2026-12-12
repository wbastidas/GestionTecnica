// Object Page del transformador: ficha, ubicación, línea de tiempo, cargabilidad, riesgo y acciones del ciclo de vida.
import {
  Bar, Button, DateTimePicker, Dialog, Input, Label, Link, MessageStrip, ObjectPage, ObjectPageSection, ObjectPageTitle,
  ObjectStatus, Option, Select, TextArea, Timeline, TimelineItem, Toolbar, ToolbarButton, Text, Breadcrumbs, BreadcrumbsItem,
} from '@ui5/webcomponents-react';
import { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Campo, Curva, DialogoAccion, Estado, MensajeError, Rejilla, Tabla, useAviso, Cargando } from '../../componentes/Comunes';
import Asistente, { type Paso } from '../../componentes/Asistente';
import BotonEscaner from '../../componentes/Escaner';
import Fotos, { aRefs, type FotoTomada } from '../../componentes/Fotos';
import Mapa from '../../componentes/Mapa';
import { api, get, patch, post, type ErrorApi } from '../../lib/api';
import { encolar } from '../../lib/bandeja';
import { aLocalInput, deLocalInput, etiqueta, fecha, fechaHora, numero, pct, uuid } from '../../lib/formato';
import { obtenerGps, useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

const ICONOS: Record<string, string> = {
  INGRESO_BODEGA: 'inbox', RECEPCION_CONFORME: 'accept', RESERVA: 'locked', LIBERACION_RESERVA: 'unlocked',
  INSTALACION: 'download', RETIRO: 'upload', INGRESO_TALLER: 'wrench', TALLER_APROBADO: 'quality-issue',
  BAJA: 'delete', HURTO: 'alert', SINIESTRO: 'warning', MEDICION: 'measure', INSPECCION: 'inspection',
  ANULACION: 'undo', CORRECCION_FICHA: 'edit', CARGA_INICIAL_SIG: 'database',
  PRUEBA_TALLER: 'lab', ALARMA_SIG: 'synchronize', TERMOGRAFIA: 'temperature', INCIDENTE: 'alert',
};

// Igual que el servidor (TRANSICIONES y PERMISOS_EXCEPCION en services/transformadores.py)
const EXCEPCION = ['trafo.excepcion', 'trafo.campo', 'trafo.aprobar_movimiento', 'trafo.ingreso'];
const PERMISO_EVENTO: Record<string, string[]> = {
  RECEPCION_CONFORME: ['trafo.recepcion'], RESERVA: ['trafo.reservar'], LIBERACION_RESERVA: ['trafo.reservar'],
  INSTALACION: ['trafo.campo'], RETIRO: ['trafo.campo'], INGRESO_TALLER: ['trafo.taller'], HURTO: EXCEPCION,
  SINIESTRO: EXCEPCION, MEDICION: ['trafo.campo'], INSPECCION: ['trafo.campo'],
};

const FOTOS_EVENTO: Record<string, string[]> = {
  INSTALACION: ['PLACA', 'ESTRUCTURA_ANTES', 'ESTRUCTURA_DESPUES', 'PUESTA_TIERRA'],
  RETIRO: ['PLACA', 'ESTRUCTURA_ANTES', 'ESTRUCTURA_DESPUES'],
  INGRESO_TALLER: ['PLACA'],
};

const PASOS_MEDICION = ['INSTALACION', 'RETIRO', 'MEDICION', 'INSPECCION'];
// Nombres de los campos de la ficha técnica, con unidades
const CAMPO_FICHA: Record<string, string> = {
  placa: 'Placa', fabricante: 'Fabricante', anio_fabricacion: 'Año de fabricación', codigo_patrimonial: 'Código patrimonial',
  tension_primaria_v: 'Tensión primaria (V)', tension_secundaria_v: 'Tensión secundaria (V)', grupo_conexion: 'Grupo de conexión',
  impedancia_pct: 'Impedancia (%)', taps: 'Taps', perdidas_vacio_w: 'Pérdidas en vacío (W)', perdidas_carga_w: 'Pérdidas con carga (W)',
  aceite_tipo: 'Tipo de aceite', aceite_volumen_l: 'Volumen de aceite (L)', aceite_rigidez_kv: 'Rigidez dieléctrica (kV)',
  pcb_certificado: 'Certificado libre de PCB', pcb_ppm: 'PCB (ppm)', tiene_medicion: 'Tiene medición', bodega: 'Bodega',
};
const nombreCampo = (k: string) => CAMPO_FICHA[k] ?? etiqueta(k);
const CON_GPS = ['INSTALACION', 'RETIRO', 'HURTO', 'SINIESTRO', 'MEDICION', 'INSPECCION'];

function DialogoEvento({ t, tipo, alCerrar, alListo }: { t: any; tipo: string; alCerrar: () => void; alListo: (msg: string) => void }) {
  const [clave] = useState(uuid); // client_uuid: el mismo en cada reintento, el servidor no duplica
  const [f, setF] = useState<any>({ fecha: aLocalInput(), observacion: '', pararrayos: false });
  const [materiales, setMateriales] = useState<{ material_codigo: string; cantidad: number }[]>([]);
  const [fotos, setFotos] = useState<FotoTomada[]>([]);
  const [error, setError] = useState<Error | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const estructuras = useDatos<any[]>(tipo === 'INSTALACION' ? '/catalogos/estructuras' : null);
  const catMateriales = useDatos<any[]>(['INSTALACION', 'RETIRO'].includes(tipo) ? '/catalogos/materiales' : null);
  const ots = useDatos<any>(tipo === 'RESERVA' || tipo === 'INSTALACION' ? '/ot?estado=ASIGNADA' : null);
  const campo = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  const fases = t.fases === 3 ? ['A', 'B', 'C'] : ['A', 'B'];
  const n = (v: any) => (v === '' || v === undefined ? undefined : Number(v));
  const porFase = (prefijo: string) => {
    const r = Object.fromEntries(fases.map((x) => [x, n(f[prefijo + x])]).filter(([, v]) => v !== undefined));
    return Object.keys(r).length ? r : undefined;
  };

  const enviar = async () => {
    setOcupado(true);
    setError(null);
    try {
      let gps: any = {};
      if (CON_GPS.includes(tipo)) {
        try {
          const g = await obtenerGps(); // el GPS funciona sin señal de datos
          gps = { lat: g.lat, lon: g.lon, gps_precision_m: g.precision };
        } catch (e) {
          if (tipo === 'INSTALACION') throw e;
        }
      }
      const protecciones = tipo === 'INSTALACION' && (f.fusible_tipo || f.fusible_amperaje || f.pararrayos)
        ? { fusible_tipo: f.fusible_tipo || undefined, fusible_amperaje: n(f.fusible_amperaje), pararrayos: f.pararrayos, pararrayos_kv: n(f.pararrayos_kv) }
        : undefined;
      const med = { tension_v: porFase('v'), corriente_a: porFase('i'), resistencia_tierra_ohm: n(f.resistencia) };
      const cuerpo = {
        client_uuid: clave, tipo, fecha: deLocalInput(f.fecha), observacion: f.observacion || undefined,
        ot_id: f.ot_id ? Number(f.ot_id) : undefined, poste_codigo: f.poste_codigo || undefined,
        estructura_codigo: f.estructura_codigo || undefined, declarar_banco: !!f.declarar_banco,
        protecciones, mediciones: Object.values(med).some((v) => v !== undefined) ? med : undefined,
        materiales: materiales.length ? materiales : undefined, fotos: aRefs(fotos), ...gps,
      };
      const ruta = `/transformadores/${t.id}/eventos`;
      const pendientes = fotos.filter((x) => x.archivo_clave);
      const aBandeja = async () => {
        await encolar({ id: clave, tipo: 'EVENTO_TRAFO', descripcion: `${etiqueta(tipo)} — transformador ${t.serie}`, ruta, cuerpo,
          fotos: pendientes.map((x) => ({ clave: x.archivo_clave!, campo: x.tipo, lat: x.lat, lon: x.lon, precision: x.precision })) });
        alListo(`${etiqueta(tipo)} guardado en el dispositivo; se enviará al recuperar la señal`);
      };
      if (!navigator.onLine || pendientes.length) return await aBandeja();
      try {
        await post(ruta, cuerpo);
      } catch (e) {
        if ((e as ErrorApi).codigo === 'sin_conexion') return await aBandeja();
        throw e;
      }
      alListo(`${etiqueta(tipo)} registrado`);
    } catch (e) {
      setError(e as Error);
    } finally {
      setOcupado(false);
    }
  };

  const pasos: Paso[] = [{
    titulo: 'Datos del movimiento', icono: 'activity-2',
    validar: () => {
      if (!f.fecha) return 'Indique la fecha y hora';
      if (tipo === 'RESERVA' && !f.ot_id) return 'Seleccione la orden de trabajo';
      if (tipo === 'INSTALACION' && !f.poste_codigo) return 'Indique o escanee el código del poste';
      if (tipo === 'INSTALACION' && !f.estructura_codigo) return 'Seleccione la estructura del catálogo';
      if (['HURTO', 'SINIESTRO'].includes(tipo) && (f.observacion ?? '').length < 5) return 'Describa lo ocurrido en la observación';
      return null;
    },
    contenido: (
      <div className="formulario">
        <div className="campo"><Label required>Fecha y hora</Label>
          <Input type="Text" value={f.fecha} onInput={campo('fecha')} placeholder="AAAA-MM-DDTHH:MM" /></div>
        {(tipo === 'RESERVA' || tipo === 'INSTALACION') && (
          <div className="campo"><Label required={tipo === 'RESERVA'}>Orden de trabajo</Label>
            <Select onChange={(e: any) => setF({ ...f, ot_id: e.detail.selectedOption.value })}>
              <Option value="">— Seleccione —</Option>
              {(ots.datos?.items ?? []).map((o: any) => <Option key={o.id} value={String(o.id)} selected={String(o.id) === f.ot_id}>{o.id_origen} · {o.descripcion?.slice(0, 50)}</Option>)}
            </Select></div>
        )}
        {(tipo === 'INSTALACION' || tipo === 'RETIRO') && (
          <div className="campo"><Label required={tipo === 'INSTALACION'}>Poste (código SIG)</Label>
            <div style={{ display: 'flex', gap: 4 }}><Input value={f.poste_codigo ?? ''} onInput={campo('poste_codigo')} style={{ flex: 1 }} />
              <BotonEscaner alLeer={(codigo) => setF((x: any) => ({ ...x, poste_codigo: codigo }))} /></div></div>
        )}
        {tipo === 'INSTALACION' && (
          <>
            <div className="campo"><Label required>Estructura (catálogo CNEL)</Label>
              <Select onChange={(e: any) => setF({ ...f, estructura_codigo: e.detail.selectedOption.value })}>
                <Option value="">— Seleccione —</Option>
                {(estructuras.datos ?? []).filter((x) => x.fases === t.fases).map((x) => (
                  <Option key={x.codigo} value={x.codigo} selected={x.codigo === f.estructura_codigo}>{x.codigo} · {x.descripcion}</Option>))}
              </Select></div>
            <div className="campo"><Label>Banco de transformadores</Label>
              <Select onChange={(e: any) => setF({ ...f, declarar_banco: e.detail.selectedOption.value === 'si' })}>
                <Option value="no" selected={!f.declarar_banco}>No</Option><Option value="si" selected={!!f.declarar_banco}>Sí, el punto es un banco</Option></Select></div>
          </>
        )}
        <div className="campo ancho"><Label required={['HURTO', 'SINIESTRO'].includes(tipo)}>Observación</Label>
          <TextArea rows={3} value={f.observacion} onInput={campo('observacion')} /></div>
      </div>
    ),
  }];

  if (PASOS_MEDICION.includes(tipo)) {
    pasos.push({
      titulo: tipo === 'INSTALACION' ? 'Protecciones y mediciones' : 'Mediciones en sitio', icono: 'measure',
      validar: () => (tipo === 'MEDICION' && !f.resistencia && !fases.some((x) => f['v' + x] || f['i' + x]) ? 'Registre al menos una medición' : null),
      contenido: (
        <div className="formulario">
          {tipo === 'INSTALACION' && (
            <>
              <div className="campo"><Label>Tirafusible (tipo)</Label><Input value={f.fusible_tipo ?? ''} onInput={campo('fusible_tipo')} placeholder="K, T, SF…" /></div>
              <div className="campo"><Label>Tirafusible (A)</Label><Input type="Number" value={f.fusible_amperaje ?? ''} onInput={campo('fusible_amperaje')} /></div>
              <div className="campo"><Label>Pararrayos</Label>
                <Select onChange={(e: any) => setF({ ...f, pararrayos: e.detail.selectedOption.value === 'si' })}>
                  <Option value="no" selected={!f.pararrayos}>No instalado</Option><Option value="si" selected={f.pararrayos}>Instalado</Option></Select></div>
              {f.pararrayos && <div className="campo"><Label>Pararrayos (kV)</Label><Input type="Number" value={f.pararrayos_kv ?? ''} onInput={campo('pararrayos_kv')} /></div>}
            </>
          )}
          {fases.map((x) => <div className="campo" key={'v' + x}><Label>Tensión fase {x} (V)</Label><Input type="Number" value={f['v' + x] ?? ''} onInput={campo('v' + x)} /></div>)}
          {fases.map((x) => <div className="campo" key={'i' + x}><Label>Corriente fase {x} (A)</Label><Input type="Number" value={f['i' + x] ?? ''} onInput={campo('i' + x)} /></div>)}
          <div className="campo"><Label>Resistencia de puesta a tierra (Ω)</Label>
            <Input type="Number" value={f.resistencia ?? ''} onInput={campo('resistencia')} /></div>
        </div>
      ),
    });
  }

  if (['INSTALACION', 'RETIRO'].includes(tipo)) {
    pasos.push({
      titulo: 'Materiales usados', icono: 'product',
      validar: () => (materiales.some((m) => !m.material_codigo || !(m.cantidad > 0)) ? 'Complete el material y la cantidad de cada fila' : null),
      contenido: (
        <div>
          {materiales.length === 0 && <Text>Sin materiales registrados.</Text>}
          {materiales.map((m, j) => {
            const mat = (catMateriales.datos ?? []).find((x) => x.codigo === m.material_codigo);
            const cm = (p: any) => setMateriales(materiales.map((x, k) => (k === j ? { ...x, ...p } : x)));
            return (
              <div key={j} className="formulario" style={{ alignItems: 'end', marginBottom: 6 }}>
                <div className="campo"><Label>Material</Label>
                  <Select onChange={(e: any) => cm({ material_codigo: e.detail.selectedOption.value })}>
                    <Option value="">— Seleccione —</Option>
                    {(catMateriales.datos ?? []).filter((x) => !x.es_transformador).map((x) => (
                      <Option key={x.codigo} value={x.codigo} selected={x.codigo === m.material_codigo}>{x.descripcion}</Option>))}
                  </Select></div>
                <div className="campo"><Label>Cantidad ({mat?.unidad ?? 'u'})</Label>
                  <Input type="Number" value={String(m.cantidad)} onInput={(e: any) => cm({ cantidad: Number(e.target.value) })} /></div>
                <Button icon="delete" design="Transparent" tooltip="Quitar" onClick={() => setMateriales(materiales.filter((_, k) => k !== j))} />
              </div>
            );
          })}
          <Button icon="add" onClick={() => setMateriales([...materiales, { material_codigo: '', cantidad: 1 }])}>Agregar material</Button>
        </div>
      ),
    });
  }

  if (FOTOS_EVENTO[tipo] || PASOS_MEDICION.includes(tipo)) {
    const obligatorias = FOTOS_EVENTO[tipo] ?? [];
    pasos.push({
      titulo: 'Fotos y confirmación', icono: 'camera',
      validar: () => {
        const faltan = obligatorias.filter((x) => !fotos.some((y) => y.tipo === x));
        return faltan.length ? `Faltan fotos obligatorias: ${faltan.map(etiqueta).join(', ')}` : null;
      },
      contenido: (
        <div>
          {obligatorias.length > 0 && <Label required>Fotos obligatorias: {obligatorias.map(etiqueta).join(', ')}</Label>}
          <Fotos valor={fotos} alCambiar={setFotos} tipos={[...obligatorias, 'OTRA']} permitirSinConexion />
          {CON_GPS.includes(tipo) && <MessageStrip hideCloseButton style={{ marginTop: 8 }}>Se tomará la ubicación GPS del dispositivo al registrar.</MessageStrip>}
          {!navigator.onLine && <MessageStrip design="Information" hideCloseButton style={{ marginTop: 8 }}>Sin señal: el movimiento se guardará en el dispositivo y se enviará al recuperar la conexión.</MessageStrip>}
        </div>
      ),
    });
  }

  return <Asistente titulo={`${etiqueta(tipo)} — ${t.serie}`} pasos={pasos} alCerrar={alCerrar} alTerminar={enviar} ocupado={ocupado} error={error} />;
}

function PerdidasNorma({ p }: { p: any }) {
  if (!p) return null;
  if (!p.aplica) return <MessageStrip hideCloseButton style={{ marginTop: 8 }}>{p.norma}: {p.motivo}.</MessageStrip>;
  const fila = (nombre: string, x: any) => ({
    nombre, real: x.real_w, max: x.max_w, exceso: x.exceso_pct,
    estado: x.cumple === null ? 'Sin dato del protocolo' : x.cumple ? 'Cumple' : 'Excede el máximo',
  });
  const filas = [fila('Pérdidas en vacío', p.vacio), fila('Pérdidas con carga', p.carga)];
  return (
    <div style={{ marginTop: '1rem' }}>
      <Label>Pérdidas del protocolo de fábrica frente a {p.norma}{p.interpolado ? ' (máximo interpolado entre potencias normalizadas)' : ''}</Label>
      <Tabla filas={2} datos={filas} columnas={[
        { Header: 'Concepto', accessor: 'nombre' },
        { Header: 'Protocolo (W)', accessor: 'real', hAlign: 'End', Cell: ({ value }) => (value === null ? '—' : numero(value)) },
        { Header: 'Máximo norma (W)', accessor: 'max', hAlign: 'End', Cell: ({ value }) => numero(value) },
        { Header: 'Diferencia', accessor: 'exceso', hAlign: 'End', Cell: ({ value }) => (value === null ? '—' : `${value > 0 ? '+' : ''}${numero(value, 1)} %`) },
        { Header: 'Resultado', accessor: 'estado', Cell: ({ value }) => (
          <ObjectStatus state={value === 'Cumple' ? 'Positive' : value === 'Excede el máximo' ? 'Negative' : 'None'}>{value}</ObjectStatus>) },
      ]} />
      {p.fuente && <small>{p.fuente}.</small>}
    </div>
  );
}

function DialogoFicha({ t, alCerrar, alListo }: { t: any; alCerrar: () => void; alListo: () => void }) {
  const editables = ['placa', 'fabricante', 'anio_fabricacion', 'codigo_patrimonial', 'impedancia_pct', 'perdidas_vacio_w',
    'perdidas_carga_w', 'aceite_volumen_l', 'aceite_tipo', 'aceite_rigidez_kv', 'pcb_certificado', 'pcb_ppm'];
  const [f, setF] = useState<any>(Object.fromEntries(editables.map((k) => [k, t[k] ?? ''])));
  const [motivo, setMotivo] = useState('');
  const [error, setError] = useState<Error | null>(null);
  const numericos = new Set(['anio_fabricacion', 'impedancia_pct', 'perdidas_vacio_w', 'perdidas_carga_w', 'aceite_volumen_l', 'aceite_rigidez_kv', 'pcb_ppm']);
  const guardar = async () => {
    try {
      const cambios: any = { motivo };
      for (const k of editables) if (String(f[k] ?? '') !== String(t[k] ?? '')) cambios[k] = f[k] === '' ? null : numericos.has(k) ? Number(f[k]) : f[k];
      await patch(`/transformadores/${t.id}/ficha`, cambios);
      alListo();
    } catch (e) {
      setError(e as Error);
    }
  };
  return (
    <Dialog open headerText="Corregir ficha técnica" onClose={alCerrar} style={{ width: 'min(44rem, 96vw)' }}
      footer={<Bar design="Footer" endContent={<><Button design="Emphasized" disabled={motivo.length < 5} onClick={guardar}>Guardar</Button>
        <Button design="Transparent" onClick={alCerrar}>Cancelar</Button></>} />}>
      <div className="formulario">
        {editables.map((k) => (
          <div className="campo" key={k}><Label>{nombreCampo(k)}</Label>
            <Input value={String(f[k] ?? '')} type={numericos.has(k) ? 'Number' : 'Text'} onInput={(e: any) => setF({ ...f, [k]: e.target.value })} /></div>
        ))}
        <div className="campo ancho"><Label required>Motivo de la corrección (queda en la historia)</Label>
          <TextArea value={motivo} onInput={(e: any) => setMotivo(e.target.value)} /></div>
      </div>
      <MensajeError error={error} />
    </Dialog>
  );
}

function DialogoPrueba({ t, alCerrar, alListo }: { t: any; alCerrar: () => void; alListo: () => void }) {
  const [f, setF] = useState<any>({ resultado: 'APROBADO', ttr: '', aislamiento: '', rigidez: '', diagnostico: '', reparacion: '' });
  const [error, setError] = useState<Error | null>(null);
  const c = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  const guardar = async () => {
    try {
      await post(`/transformadores/${t.id}/pruebas`, {
        pruebas: { relacion_transformacion_ttr: f.ttr, resistencia_aislamiento_mohm: f.aislamiento },
        diagnostico: f.diagnostico, resultado: f.resultado, reparacion: f.reparacion || undefined,
        aceite_rigidez_kv: f.rigidez ? Number(f.rigidez) : undefined,
      });
      alListo();
    } catch (e) {
      setError(e as Error);
    }
  };
  return (
    <Dialog open headerText="Pruebas de taller" onClose={alCerrar} style={{ width: 'min(40rem, 96vw)' }}
      footer={<Bar design="Footer" endContent={<><Button design="Emphasized" onClick={guardar}>Registrar</Button><Button design="Transparent" onClick={alCerrar}>Cancelar</Button></>} />}>
      <div className="formulario">
        <div className="campo"><Label>Relación de transformación (TTR)</Label><Input value={f.ttr} onInput={c('ttr')} /></div>
        <div className="campo"><Label>Resistencia de aislamiento (MΩ)</Label><Input value={f.aislamiento} onInput={c('aislamiento')} /></div>
        <div className="campo"><Label>Rigidez dieléctrica del aceite (kV)</Label><Input type="Number" value={f.rigidez} onInput={c('rigidez')} /></div>
        <div className="campo"><Label required>Resultado</Label>
          <Select onChange={(e: any) => setF({ ...f, resultado: e.detail.selectedOption.value })}>
            <Option value="APROBADO">Aprobado — vuelve a bodega</Option><Option value="REPARABLE">Reparable</Option>
            <Option value="PROPUESTA_BAJA">Propuesta de baja</Option></Select></div>
        <div className="campo ancho"><Label required>Diagnóstico</Label><TextArea value={f.diagnostico} onInput={c('diagnostico')} /></div>
        <div className="campo ancho"><Label>Reparación realizada</Label><TextArea value={f.reparacion} onInput={c('reparacion')} /></div>
      </div>
      <MensajeError error={error} />
    </Dialog>
  );
}

function DialogoBaja({ t, alCerrar, alListo }: { t: any; alCerrar: () => void; alListo: () => void }) {
  const [motivo, setMotivo] = useState(t.estado === 'HURTADO' ? 'HURTO' : t.estado === 'SINIESTRADO' ? 'SINIESTRO' : 'TALLER');
  const [informe, setInforme] = useState<File | null>(null);
  const [aceite, setAceite] = useState({ gestor: '', manifiesto: '', litros: '' });
  const [error, setError] = useState<Error | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const enviar = async () => {
    setOcupado(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append('archivo', informe!);
      fd.append('bucket', 'documentos');
      const a = await api<{ id: number }>('/archivos', { formulario: fd });
      await post(`/transformadores/${t.id}/baja`, { motivo, informe_archivo_id: a.id,
        disposicion_aceite: { gestor_ambiental: aceite.gestor, manifiesto: aceite.manifiesto, litros: Number(aceite.litros || 0) } });
      alListo();
    } catch (e) {
      setError(e as Error);
    } finally {
      setOcupado(false);
    }
  };
  const pasos: Paso[] = [
    {
      titulo: 'Motivo e informe', icono: 'document',
      validar: () => (!informe ? 'Adjunte el informe técnico (PDF o imagen)' : null),
      contenido: (
        <div className="formulario">
          <div className="campo"><Label>Motivo</Label>
            <Select onChange={(e: any) => setMotivo(e.detail.selectedOption.value)}>
              {['TALLER', 'HURTO', 'SINIESTRO'].map((m) => <Option key={m} value={m} selected={m === motivo}>{etiqueta(m)}</Option>)}</Select></div>
          <div className="campo"><Label required>Informe técnico</Label>
            <input type="file" accept="application/pdf,image/*" onChange={(e) => setInforme(e.target.files?.[0] ?? null)} />
            {informe && <small>{informe.name}</small>}</div>
        </div>
      ),
    },
    {
      titulo: 'Disposición del aceite', icono: 'lab',
      validar: () => (aceite.gestor.trim().length < 3 ? 'Indique el gestor ambiental autorizado' : null),
      contenido: (
        <div className="formulario">
          <div className="campo"><Label required>Gestor ambiental del aceite</Label><Input value={aceite.gestor} onInput={(e: any) => setAceite({ ...aceite, gestor: e.target.value })} /></div>
          <div className="campo"><Label>N.º de manifiesto</Label><Input value={aceite.manifiesto} onInput={(e: any) => setAceite({ ...aceite, manifiesto: e.target.value })} /></div>
          <div className="campo"><Label>Litros de aceite</Label><Input type="Number" value={aceite.litros} onInput={(e: any) => setAceite({ ...aceite, litros: e.target.value })} /></div>
          {t.pcb_certificado === false && <MessageStrip design="Critical" hideCloseButton>El equipo no tiene certificado de PCB: el gestor debe estar autorizado para residuos con PCB.</MessageStrip>}
        </div>
      ),
    },
    {
      titulo: 'Revisión', icono: 'approvals',
      contenido: (
        <div>
          <MessageStrip hideCloseButton>La baja requiere aprobación del jefe y del director (personas distintas). Usted no podrá aprobarla.</MessageStrip>
          <Rejilla min={160}>
            <Campo etiqueta="Transformador">{t.serie} · {numero(t.potencia_kva)} kVA</Campo>
            <Campo etiqueta="Motivo">{etiqueta(motivo)}</Campo>
            <Campo etiqueta="Informe">{informe?.name ?? '—'}</Campo>
            <Campo etiqueta="Gestor del aceite">{aceite.gestor || '—'}</Campo>
            <Campo etiqueta="Manifiesto">{aceite.manifiesto || '—'}</Campo>
            <Campo etiqueta="Litros">{aceite.litros || '—'}</Campo>
          </Rejilla>
        </div>
      ),
    },
  ];
  return <Asistente titulo={`Proponer baja — ${t.serie}`} pasos={pasos} alCerrar={alCerrar} alTerminar={enviar} textoFinal="Enviar a aprobación"
    disenoFinal="Negative" ocupado={ocupado} error={error} ancho="40rem" />;
}

export default function Detalle() {
  const { id } = useParams();
  const nav = useNavigate();
  const aviso = useAviso();
  const { tiene } = useSesion();
  const ficha = useDatos<any>(`/transformadores/${id}`);
  const linea = useDatos<any[]>(`/transformadores/${id}/linea-tiempo`);
  const puntos = useDatos<any[]>(`/transformadores/${id}/puntos`);
  const riesgo = useDatos<any>(tiene('riesgo.ver') ? `/riesgo/transformador/${id}` : null);
  const [dialogo, setDialogo] = useState<string | null>(null);
  const [anular, setAnular] = useState<any>(null);
  const [fechaHist, setFechaHist] = useState('');
  const [historica, setHistorica] = useState<any>(null);
  const [errHist, setErrHist] = useState<Error | null>(null);
  const t = ficha.datos;
  const recargar = () => {
    void ficha.recargar();
    void linea.recargar();
    void puntos.recargar();
  };
  const listo = (msg: string) => () => {
    setDialogo(null);
    aviso(msg);
    recargar();
  };

  if (ficha.error) return <MensajeError error={ficha.error} />;
  if (!t) return <Cargando activo />;
  const c = t.cargabilidad;
  const eventos = (linea.datos ?? []).filter((x) => x.clase === 'EVENTO');
  const ultimoCambio = [...eventos].reverse().find((e) => !e.anulado && e.tipo !== 'ANULACION' && e.estado_nuevo && e.estado_anterior !== e.estado_nuevo);

  return (
    <>
      <ObjectPage
        titleArea={
          <ObjectPageTitle
            header={`Transformador ${t.serie}`}
            subHeader={`${numero(t.potencia_kva)} kVA · ${t.fases === 1 ? 'Monofásico' : 'Trifásico'} · ${etiqueta(t.tipo)}`}
            breadcrumbs={<Breadcrumbs onItemClick={() => nav('/transformadores')}><BreadcrumbsItem>Transformadores</BreadcrumbsItem><BreadcrumbsItem>{t.serie}</BreadcrumbsItem></Breadcrumbs>}
            actionsBar={
              <Toolbar design="Transparent">
                {t.transiciones_posibles.filter((ev: string) => tiene(...(PERMISO_EVENTO[ev] ?? []))).map((ev: string) => (
                  <ToolbarButton key={ev} text={etiqueta(ev)} design={ev === 'INSTALACION' ? 'Emphasized' : 'Default'} onClick={() => setDialogo(ev)} />
                ))}
                {t.estado === 'EN_TALLER' && tiene('trafo.taller') && <ToolbarButton text="Pruebas de taller" onClick={() => setDialogo('PRUEBA')} />}
                {['EN_TALLER', 'HURTADO', 'SINIESTRADO'].includes(t.estado) && tiene('trafo.solicitar_baja') && !t.solicitud_baja?.estado?.startsWith('PENDIENTE') &&
                  <ToolbarButton text="Proponer baja" design="Negative" onClick={() => setDialogo('BAJA')} />}
                {tiene('trafo.editar_ficha') && <ToolbarButton text="Corregir ficha" icon="edit" onClick={() => setDialogo('FICHA')} />}
                {ultimoCambio && tiene('trafo.anular_evento') && <ToolbarButton text="Anular último movimiento" icon="undo" design="Transparent" onClick={() => setAnular(ultimoCambio)} />}
              </Toolbar>
            }>
            <ObjectStatus state={t.estado === 'INSTALADO' ? 'Positive' : ['HURTADO', 'SINIESTRADO'].includes(t.estado) ? 'Negative' : 'Information'} large>
              {etiqueta(t.estado)}
            </ObjectStatus>
          </ObjectPageTitle>
        }
        headerArea={
          <Rejilla>
            <Campo etiqueta="Código SIG">{t.codigo_sig}</Campo>
            <Campo etiqueta="Código patrimonial">{t.codigo_patrimonial}</Campo>
            <Campo etiqueta="Ubicación">{t.punto ? `${t.punto.codigo} · ${t.zona?.nombre ?? ''}` : t.bodega ?? '—'}</Campo>
            <Campo etiqueta="Alimentador">{t.alimentador ? `${t.alimentador.nombre} (${t.subestacion?.nombre ?? ''})` : '—'}</Campo>
            <Campo etiqueta="Cargabilidad">{c ? <Estado valor={c.banda} texto={`${etiqueta(c.banda)} · FU máx ${pct(c.fu_max)}`} /> : '—'}</Campo>
            <Campo etiqueta="Riesgo">{t.riesgo ? <Estado valor={t.riesgo.banda} texto={`${etiqueta(t.riesgo.banda)} · ${numero(t.riesgo.riesgo, 1)}`} /> : '—'}</Campo>
            <Campo etiqueta="Alarmas SIG abiertas">{t.alarmas_abiertas}</Campo>
          </Rejilla>
        }
      >
        <ObjectPageSection id="ficha" titleText="Ficha técnica">
          <Rejilla>
            {['placa', 'fabricante', 'anio_fabricacion', 'tension_primaria_v', 'tension_secundaria_v', 'grupo_conexion', 'impedancia_pct', 'taps',
              'perdidas_vacio_w', 'perdidas_carga_w', 'aceite_tipo', 'aceite_volumen_l', 'aceite_rigidez_kv', 'pcb_certificado', 'pcb_ppm', 'tiene_medicion', 'bodega']
              .map((k) => <Campo key={k} etiqueta={nombreCampo(k)}>{t[k] === true ? 'Sí' : t[k] === false ? 'No' : t[k] ?? '—'}</Campo>)}
          </Rejilla>
          <PerdidasNorma p={t.perdidas_norma} />
          <div style={{ marginTop: '1rem', display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
            <div className="campo"><Label>Ver la ficha tal como estaba en</Label>
              <DateTimePicker value={fechaHist} formatPattern="yyyy-MM-dd'T'HH:mm" onChange={(e: any) => setFechaHist(e.detail.value)} /></div>
            <Button disabled={!fechaHist} onClick={async () => {
              setErrHist(null);
              try { setHistorica(await get(`/transformadores/${id}/a-fecha?fecha=${encodeURIComponent(deLocalInput(fechaHist))}`)); } catch (e) { setHistorica(null); setErrHist(e as Error); }
            }}>Consultar</Button>
          </div>
          <MensajeError error={errHist} />
          {historica && (
            <MessageStrip design="Information" onClose={() => setHistorica(null)} style={{ marginTop: 8 }}>
              Al {fechaHora(deLocalInput(fechaHist))}: estado {etiqueta(historica.estado)}, {numero(historica.potencia_kva)} kVA,
              fabricante {historica.fabricante ?? '—'}, placa {historica.placa ?? '—'}, punto {historica.punto_instalacion_id ?? 'ninguno'}.
            </MessageStrip>
          )}
        </ObjectPageSection>

        <ObjectPageSection id="ubicacion" titleText="Ubicación e historia de puntos">
          <div className="lado-a-lado">
            <Mapa alto={320} puntos={(puntos.datos ?? []).map((p, i, arr) => ({ id: p.punto_id + '-' + i, lat: p.lat, lon: p.lon,
              color: i === arr.length - 1 && t.estado === 'INSTALADO' ? '#36a41d' : '#8396a8', titulo: p.punto, detalle: `${etiqueta(p.tipo)} · ${fecha(p.fecha)}` }))} />
            <Tabla filas={6} datos={puntos.datos} columnas={[
              { Header: 'Fecha', accessor: 'fecha', Cell: ({ value }) => fecha(value) },
              { Header: 'Movimiento', accessor: 'tipo', Cell: ({ value }) => etiqueta(value) },
              { Header: 'Punto', accessor: 'punto' },
              { Header: 'Estructura', accessor: 'estructura' },
            ]} />
          </div>
        </ObjectPageSection>

        <ObjectPageSection id="historia" titleText="Línea de tiempo">
          <Cargando activo={linea.cargando} />
          <Timeline layout="Vertical">
            {[...(linea.datos ?? [])].reverse().map((x: any) => {
              const tipo = x.clase === 'EVENTO' ? x.tipo : x.clase;
              return (
                <TimelineItem key={x.clase + x.id} icon={ICONOS[tipo] ?? 'circle-task'} titleText={`${etiqueta(tipo)}${x.anulado ? ' (anulado)' : ''}`}
                  subtitleText={`${fechaHora(x.fecha)}${x.registrado_por_nombre ? ' · ' + x.registrado_por_nombre : ''}`}
                  name={x.estado_nuevo ? `${etiqueta(x.estado_anterior)} → ${etiqueta(x.estado_nuevo)}` : undefined}>
                  <div style={{ opacity: x.anulado ? 0.6 : 1 }}>
                    {x.observacion && <Text>{x.observacion}</Text>}
                    {x.motivo_anulacion && <Text>Motivo: {x.motivo_anulacion}</Text>}
                    {x.ot && <div><Label>OT:</Label> {x.ot.id_origen} — {x.ot.descripcion}</div>}
                    {x.cuadrilla && <div><Label>Cuadrilla:</Label> {x.cuadrilla} {x.responsables ? '· ' + x.responsables.join(', ') : ''}</div>}
                    {x.estructura_codigo && <div><Label>Estructura:</Label> {x.estructura_codigo}</div>}
                    {x.clase === 'PRUEBA_TALLER' && <div><Estado valor={x.resultado} /> {x.diagnostico}</div>}
                    {x.clase === 'ALARMA_SIG' && <div><Estado valor={x.estado} /> {x.descripcion} <Link onClick={() => nav(`/sig/alarmas/${x.id}`)}>Ver alarma</Link></div>}
                    {x.clase === 'TERMOGRAFIA' && <div>ΔT {x.delta_t_c} °C · clase NETA {x.clasificacion_neta}</div>}
                    {x.clase === 'INCIDENTE' && <div>{x.codigo} · {etiqueta(x.tipo)} · <Estado valor={x.estado} /></div>}
                    {x.revision && <div><Label>Revisión:</Label> <Estado valor={x.revision.decision} /> {x.revision.comentario}</div>}
                    {x.fotos?.length > 0 && (
                      <div className="fotos" style={{ marginTop: 4 }}>
                        {x.fotos.map((f: any) => f.url
                          ? <a key={f.archivo_id} href={f.url} target="_blank" rel="noreferrer" title={`${etiqueta(f.tipo)} · SHA-256 ${f.sha256.slice(0, 12)}…`}><img src={f.url} alt={etiqueta(f.tipo)} /></a>
                          : <span key={f.archivo_id}>Foto anulada: {f.motivo_anulacion}</span>)}
                      </div>
                    )}
                  </div>
                </TimelineItem>
              );
            })}
          </Timeline>
        </ObjectPageSection>

        <ObjectPageSection id="carga" titleText="Cargabilidad y riesgo">
          {c ? (
            <div className="lado-a-lado">
              <div>
                <Rejilla min={150}>
                  <Campo etiqueta="Período">{c.periodo}</Campo>
                  <Campo etiqueta="Clientes">{c.num_clientes}</Campo>
                  <Campo etiqueta="FU máximo">{pct(c.fu_max)}</Campo>
                  <Campo etiqueta="FU medio">{pct(c.fu_medio)}</Campo>
                  <Campo etiqueta="Horas sobre 100 %">{c.horas_sobre_100}</Campo>
                  <Campo etiqueta="Punto caliente máx.">{numero(c.punto_caliente_max_c, 1)} °C</Campo>
                  <Campo etiqueta="Envejecimiento equivalente">{numero(c.faa_equivalente, 2)}</Campo>
                  <Campo etiqueta="Pérdida de vida">{numero(c.perdida_vida_horas, 1)} h</Campo>
                  <Campo etiqueta="Confianza">{etiqueta(c.confianza)}</Campo>
                  <Campo etiqueta="Factor k medio">{numero(c.k_medio, 2)}</Campo>
                </Rejilla>
                {c.requiere_medicion_campo && <MessageStrip design="Critical" hideCloseButton style={{ marginTop: 8 }}>Requiere medición en campo: {c.motivo_medicion}</MessageStrip>}
                {c.sugerencia && <MessageStrip design="Information" hideCloseButton style={{ marginTop: 8 }}>Sugerencia: {c.sugerencia}</MessageStrip>}
              </div>
              <Curva max={Math.max(1.2, ...(c.curva_dia_max ?? [0]))} series={[
                { nombre: 'Día típico (p.u.)', valores: c.curva_dia_tipico ?? [], color: '#0070f2' },
                { nombre: 'Día máximo (p.u.)', valores: c.curva_dia_max ?? [], color: '#d20a0a' },
                { nombre: 'Nominal', valores: Array(24).fill(1), color: '#8396a8', punteada: true },
              ]} />
            </div>
          ) : <Text>Sin cálculo de cargabilidad (no instalado o sin datos).</Text>}
          {riesgo.datos && (
            <div style={{ marginTop: '1rem' }}>
              <Label>Factores del riesgo ({riesgo.datos.periodo}) — probabilidad {numero(riesgo.datos.nivel_probabilidad)} × consecuencia {numero(riesgo.datos.nivel_consecuencia)}</Label>
              <Tabla filas={8} datos={riesgo.datos.factores} columnas={[
                { Header: 'Factor', accessor: 'factor', Cell: ({ value }) => etiqueta(value) },
                { Header: 'Aporta a', accessor: 'aporta_a', Cell: ({ value }) => etiqueta(value) },
                { Header: 'Puntaje', accessor: 'puntaje', hAlign: 'End', Cell: ({ value }) => numero(value, 1) },
                { Header: 'Peso', accessor: 'peso', hAlign: 'End', Cell: ({ value }) => numero(value, 2) },
                { Header: 'Explicación', accessor: 'explicacion', minWidth: 260 },
              ]} />
            </div>
          )}
        </ObjectPageSection>
      </ObjectPage>

      {dialogo && PERMISO_EVENTO[dialogo] && <DialogoEvento t={t} tipo={dialogo} alCerrar={() => setDialogo(null)} alListo={(msg) => listo(msg)()} />}
      {dialogo === 'FICHA' && <DialogoFicha t={t} alCerrar={() => setDialogo(null)} alListo={listo('Ficha corregida')} />}
      {dialogo === 'PRUEBA' && <DialogoPrueba t={t} alCerrar={() => setDialogo(null)} alListo={listo('Pruebas registradas')} />}
      {dialogo === 'BAJA' && <DialogoBaja t={t} alCerrar={() => setDialogo(null)} alListo={listo('Solicitud de baja enviada')} />}
      <DialogoAccion abierto={!!anular} titulo="Anular movimiento" boton="Anular" diseno="Negative" obligatorio
        texto={anular ? `Se creará un evento de anulación para "${etiqueta(anular.tipo)}" del ${fechaHora(anular.fecha)}. El registro original se conserva.` : ''}
        comentario="Motivo (mínimo 10 caracteres)" alCerrar={() => setAnular(null)}
        alConfirmar={async (motivo) => {
          await post(`/transformadores/${t.id}/anulaciones`, { evento_id: anular.id, motivo });
          aviso('Movimiento anulado');
          recargar();
        }} />
    </>
  );
}
