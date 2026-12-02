import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import gateway  # noqa: E402


class TestGateway(unittest.TestCase):
    def test_no_sale_de_web(self):
        self.assertIsNone(gateway.ruta_estatica("/musica/../../app.py"))
        self.assertIsNone(gateway.ruta_estatica("/../node.py"))
        self.assertIsNone(gateway.ruta_estatica("/%2e%2e/node.py"))

    def test_sirve_index(self):
        self.assertEqual(gateway.ruta_estatica("/").name, "index.html")

    def test_sirve_catalogo(self):
        self.assertEqual(gateway.ruta_estatica("/catalogo.json?x=1").name, "catalogo.json")

    def test_args_no_pisan_parametros_del_cliente(self):
        self.assertEqual(gateway.limpiar_args({"op": "x", "node": "n1", "cancion": "c1"}), {"cancion": "c1"})

    def test_comandos_falla(self):
        estado = {"n1": {"role": "follower"}, "n2": {"role": "leader"}, "n3": None}
        self.assertEqual(gateway.comandos_falla("tirar_lider", estado), [["kill", "leader"]])
        self.assertEqual(gateway.comandos_falla("tirar_seguidora", estado), [["kill", "n1"]])
        self.assertEqual(gateway.comandos_falla("reparar", estado), [["start", "n3"]])
        self.assertEqual(gateway.comandos_falla("reparar", estado, red_rota=True), [["heal"], ["start", "n3"]])
        self.assertEqual(gateway.comandos_falla("tirar_seguidora", {"n1": {"role": "leader"}, "n2": None}), [])
        self.assertIsNone(gateway.comandos_falla("rm -rf", estado))

    def test_confiable(self):
        self.assertTrue(gateway.confiable("127.0.0.1"))
        self.assertTrue(gateway.confiable("100.114.156.21"))  # Tailscale
        self.assertFalse(gateway.confiable("192.168.0.20"))  # alguien en el Wi-Fi
        self.assertFalse(gateway.confiable("nada"))

    def test_control(self):
        o = gateway.actualizar_control({})["orden"]
        c = gateway.actualizar_control({"activa": True, "paso": 3, "ejecutar": True})
        self.assertEqual((c["activa"], c["paso"], c["orden"], c["corriendo"]), (True, 3, o + 1, True))
        self.assertEqual(gateway.actualizar_control({"ejecutar": True})["orden"], o + 1)  # doble toque: se ignora
        c = gateway.actualizar_control({"resultado": {"orden": o, "paso": 3, "items": []}})  # viejo: se ignora
        self.assertTrue(c["corriendo"])
        c = gateway.actualizar_control({"resultado": {"orden": o + 1, "paso": 3, "items": [{"ok": True, "txt": "x"}]}})
        self.assertEqual((c["corriendo"], len(c["resultado"]["items"])), (False, 1))
        c = gateway.actualizar_control({"paso": 4})  # cambiar de paso borra el resultado
        self.assertIsNone(c["resultado"])

    def test_canciones_con_like(self):
        hist = [{"op": "like", "args": {"cancion": "c3", "usuario": "ana"}},
                {"op": "agregar", "args": {"cancion": "c1"}},
                {"op": "like", "args": {"cancion": "c1", "usuario": "beto"}},
                {"op": "like", "args": {"cancion": "c3", "usuario": "beto"}}]
        self.assertEqual(gateway.canciones_con_like(hist), ["c1", "c3"])

    def test_no_existe(self):
        self.assertIsNone(gateway.ruta_estatica("/nada.txt"))


if __name__ == "__main__":
    unittest.main()
