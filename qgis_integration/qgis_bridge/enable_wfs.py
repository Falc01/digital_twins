import zipfile
import xml.etree.ElementTree as ET
import os
import argparse
import sys
import tempfile


def enable_wfs_for_project(qgz_path: str) -> bool:
    if not os.path.exists(qgz_path):
        print(f"[enable_wfs] Projeto não encontrado: {qgz_path}")
        return False

    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            # 1. Extrair todo o conteúdo do .qgz (preservando quaisquer *_styles.db)
            try:
                with zipfile.ZipFile(qgz_path, "r") as z:
                    z.extractall(tmpdir)
            except Exception as e:
                print(f"[enable_wfs] Erro ao extrair projeto .qgz: {e}")
                return False

            qgs_candidates = []
            for root_dir, _, files in os.walk(tmpdir):
                for fname in files:
                    if fname.endswith(".qgs"):
                        qgs_candidates.append(os.path.join(root_dir, fname))

            if not qgs_candidates:
                print("[enable_wfs] Nenhum arquivo .qgs encontrado dentro do .qgz.")
                return False

            qgs_file = qgs_candidates[0]

            # 2. Ler XML e injetar propriedades WFS
            try:
                tree = ET.parse(qgs_file)
                root = tree.getroot()

                properties = root.find(".//properties")
                if properties is not None:
                    for child in list(properties):
                        if child.tag in ["WFSLayers", "WFSTLayers"]:
                            properties.remove(child)

                    layer_ids = []
                    for l in root.findall(".//maplayer"):
                        if l.get("type") == "vector":
                            layer_id_node = l.find("id")
                            layer_name_node = l.find("layername")
                            if layer_id_node is not None and layer_name_node is not None:
                                layer_ids.append(layer_id_node.text)
                                print(f"[enable_wfs] Habilitando WFS para: '{layer_name_node.text}'")

                    if layer_ids:
                        wfs_layers = ET.SubElement(properties, "WFSLayers", {"type": "QStringList"})
                        for lid in layer_ids:
                            val = ET.SubElement(wfs_layers, "value")
                            val.text = lid
                        print(f"[enable_wfs] Configuração WFS injetada para {len(layer_ids)} camadas.")
                    else:
                        print("[enable_wfs] Nenhuma camada vetorial encontrada no XML do projeto.")
                else:
                    print("[enable_wfs] Erro: seção de propriedades do projeto QGIS não encontrada.")
                    return False

                tree.write(qgs_file, encoding="utf-8", xml_declaration=True)
            except Exception as e:
                print(f"[enable_wfs] Erro ao processar XML do QGS: {e}")
                return False

            # 3. Re-compactar de forma atômica preservando todos os artefatos do projeto
            tmp_qgz = f"{qgz_path}.tmp"
            try:
                with zipfile.ZipFile(tmp_qgz, "w", compression=zipfile.ZIP_DEFLATED) as z:
                    for root_dir, _, files in os.walk(tmpdir):
                        for fname in files:
                            full_path = os.path.join(root_dir, fname)
                            arcname = os.path.relpath(full_path, tmpdir)
                            z.write(full_path, arcname)
                os.replace(tmp_qgz, qgz_path)
            except Exception as e:
                if os.path.exists(tmp_qgz):
                    try:
                        os.remove(tmp_qgz)
                    except OSError:
                        pass
                print(f"[enable_wfs] Erro ao re-compactar arquivo .qgz: {e}")
                return False
    except Exception as e:
        print(f"[enable_wfs] Erro inesperado ao habilitar WFS: {e}")
        return False

    print("[enable_wfs] Processamento WFS finalizado com sucesso.")
    return True

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Injetor de WFS Headless para projetos QGIS")
    parser.add_argument("--project", required=True, help="Caminho do arquivo do projeto QGIS (.qgz)")
    args = parser.parse_args()
    
    success = enable_wfs_for_project(args.project)
    sys.exit(0 if success else 1)
