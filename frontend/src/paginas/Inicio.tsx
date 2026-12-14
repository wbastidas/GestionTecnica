// Launchpad: mosaicos según el rol (patrón Fiori).
import { Card, CardHeader, FlexBox, Text, Title } from '@ui5/webcomponents-react';
import { useEffect, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { Barras, Cargando, MensajeError } from '../componentes/Comunes';
import { COLORES_BANDA, etiqueta, numero, PRIORIDADES } from '../lib/formato';
import { useDatos } from '../lib/hooks';
import { useSesion } from '../lib/sesion';

function Mosaico({ titulo, sub, cifra, ruta, icono, children }: { titulo: string; sub?: string; cifra?: ReactNode; ruta: string; icono?: string; children?: ReactNode }) {
  const nav = useNavigate();
  return (
    <Card className="mosaico" onClick={() => nav(ruta)} header={<CardHeader titleText={titulo} subtitleText={sub} interactive
      avatar={icono ? <ui5-icon name={icono} /> : undefined} onClick={() => nav(ruta)} />}>
      <div style={{ padding: '0 1rem 1rem' }}>
        {cifra !== undefined && <div className="cifra">{cifra}</div>}
        {children}
      </div>
    </Card>
  );
}

export default function Inicio() {
  const { usuario } = useSesion();
  const nav = useNavigate();
  const { datos: m, error, cargando } = useDatos<any>('/inicio');

  useEffect(() => {
    if (sessionStorage.getItem('ir_a_vista') && usuario && usuario.vista_inicial !== '/') {
      sessionStorage.removeItem('ir_a_vista');
      nav(usuario.vista_inicial, { replace: true });
    } else sessionStorage.removeItem('ir_a_vista');
  }, [usuario, nav]);

  return (
    <>
      <FlexBox direction="Column" style={{ marginBottom: '1rem' }}>
        <Title level="H3">Hola, {usuario?.nombre.split(' ')[0]}</Title>
        <Text>{usuario?.ambito.todo ? 'Ámbito: toda la unidad de negocio' : 'Ámbito: ' + usuario?.ambito.zonas.map((z) => z.nombre).join(', ')}</Text>
      </FlexBox>
      <MensajeError error={error} />
      <Cargando activo={cargando && !m} />
      {m && (
        <div className="mosaicos">
          {m.incidentes && (
            <Mosaico titulo="Incidentes abiertos" sub={`${m.incidentes.ultimas_24h} en las últimas 24 h`} cifra={m.incidentes.abiertos} ruta="/incidentes" icono="alert">
              <Barras colores={{ Crítica: '#bb0000', Alta: '#e76500', Media: '#0a6ed1', Baja: '#6a6d70' }} datos={[1, 2, 3, 4].map((p) => ({ etiqueta: PRIORIDADES[p].texto, valor: m.incidentes.por_prioridad[p] ?? 0 }))} alto={10} />
            </Mosaico>
          )}
          {m.alarmas_sig && (
            <Mosaico titulo="Alarmas SIG abiertas" sub={`${m.alarmas_sig.vencidas} vencidas · ${m.solicitudes_sig?.pendientes ?? 0} solicitudes al Área SIG`}
              cifra={m.alarmas_sig.abiertas} ruta="/sig/alarmas" icono="synchronize">
              <Text>Alta: {m.alarmas_sig.por_severidad.ALTA ?? 0} · Media: {m.alarmas_sig.por_severidad.MEDIA ?? 0} · Baja: {m.alarmas_sig.por_severidad.BAJA ?? 0}</Text>
            </Mosaico>
          )}
          {m.movimientos_pendientes && (
            <Mosaico titulo="Movimientos por revisar" sub="Instalaciones, retiros y excepciones" cifra={m.movimientos_pendientes.n} ruta="/transformadores/movimientos" icono="inspection" />
          )}
          {m.reportes_por_aprobar && (
            <Mosaico titulo="Reportes diarios por aprobar" cifra={m.reportes_por_aprobar.n} ruta="/reportes?estado=ENVIADO,REVISADO" icono="activity-2" />
          )}
          {m.mis_reportes_devueltos && (
            <Mosaico titulo="Mis reportes devueltos" sub="Corrija y vuelva a enviar" cifra={m.mis_reportes_devueltos.n} ruta="/reportes?estado=DEVUELTO" icono="undo" />
          )}
          {m.mis_horas_extras && (
            <Mosaico titulo="Horas extras por confirmar" sub="Armadas con la evidencia del día" cifra={m.mis_horas_extras.por_confirmar} ruta="/horas-extras?propias=true" icono="time-overtime" />
          )}
          {m.horas_extras && (
            <Mosaico titulo="Horas extras en flujo" cifra={Object.values(m.horas_extras.por_estado as Record<string, number>).reduce((a, b) => a + b, 0)} ruta="/horas-extras" icono="approvals">
              <Text>{Object.entries(m.horas_extras.por_estado).map(([k, v]) => `${etiqueta(k)}: ${v}`).join(' · ') || 'Sin pendientes'}</Text>
            </Mosaico>
          )}
          {m.contratacion && (
            <Mosaico titulo="Contratación pública" sub={`${m.contratacion.vencidos} con etapa vencida · ${m.contratacion.por_revisar} documentos por revisar`}
              cifra={`${m.contratacion.abiertos} en curso`} ruta="/contratacion" icono="document-text" />
          )}
          {m.transformadores && (
            <Mosaico titulo="Transformadores" sub="Por estado" cifra={numero(m.transformadores.total)} ruta="/transformadores" icono="energy-saving-lightbulb">
              <Text>{Object.entries(m.transformadores.por_estado).map(([k, v]) => `${etiqueta(k)}: ${v}`).join(' · ')}</Text>
            </Mosaico>
          )}
          {m.bajas_pendientes && <Mosaico titulo="Bajas por aprobar" cifra={m.bajas_pendientes.n} ruta="/transformadores/bajas" icono="delete" />}
          {m.cargabilidad && (
            <Mosaico titulo="Cargabilidad" sub={`Período ${m.cargabilidad.periodo} · ${m.cargabilidad.requieren_medicion} requieren medición`} ruta="/cargabilidad" icono="line-chart">
              <Barras datos={['SUBUTILIZADO', 'NORMAL', 'ALTO', 'SOBRECARGADO'].map((b) => ({ etiqueta: etiqueta(b), clave: b, valor: m.cargabilidad.por_banda[b] ?? 0 }))} colores={COLORES_BANDA} alto={10} />
            </Mosaico>
          )}
          {m.riesgo && (
            <Mosaico titulo="Riesgo de falla" sub={`Período ${m.riesgo.periodo}`} cifra={(m.riesgo.por_banda.CRITICO ?? 0) + ' críticos'} ruta="/riesgo" icono="warning">
              <Barras datos={['BAJO', 'MEDIO', 'ALTO', 'CRITICO'].map((b) => ({ etiqueta: etiqueta(b), clave: b, valor: m.riesgo.por_banda[b] ?? 0 }))} colores={COLORES_BANDA} alto={10} />
            </Mosaico>
          )}
        </div>
      )}
    </>
  );
}
