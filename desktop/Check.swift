// Only compiled into the disposable database smoke test.
import Cocoa
import WebKit

extension Studio {
    func check() {
        let password = readLine()!
        let checks = [
            ("login", "!!document.querySelector('#login')", "document.querySelector('#u').value='desktop_test';document.querySelector('#p').value='\(password)';document.querySelector('#login').requestSubmit()"),
            ("catalog", "document.querySelectorAll('#catalog-results article').length===\(CommandLine.arguments[2])", "location.href='/#/blog'"),
            ("blogs", "document.querySelectorAll('.post').length===\(CommandLine.arguments[3])", "location.href='/studio/#/figures'"),
            ("figures", "document.querySelector('.fig-window img')?.naturalWidth>0", "location.hash='#/arch'"),
            ("architectures", "document.querySelectorAll('.arch-card').length>=5", "location.hash='#/arch/detr-r50'"),
            ("Netron detr-r50", "document.querySelector('iframe.netron')?.contentDocument?.querySelectorAll('.graph-node').length===896", "location.hash='#/arch/deformable-detr'"),
            ("Netron deformable-detr", "document.querySelector('iframe.netron')?.contentDocument?.querySelectorAll('.graph-node').length===1755", "location.hash='#/arch/dino-4scale'"),
            ("Netron dino-4scale", "document.querySelector('iframe.netron')?.contentDocument?.querySelectorAll('.graph-node').length===2298", "location.hash='#/arch/rt-detr-r50vd'"),
            ("Netron rt-detr-r50vd", "document.querySelector('iframe.netron')?.contentDocument?.querySelectorAll('.graph-node').length===1184", "location.hash='#/arch/rf-detr-base'"),
            ("Netron rf-detr-base", "document.querySelector('iframe.netron')?.contentDocument?.querySelectorAll('.graph-node').length===880", "location.href='/workspace'"),
            ("workspace", "document.querySelectorAll('nav button').length>=4", "document.querySelectorAll('nav button')[2].click()"),
            ("workspace catalog sync", "document.querySelector('#total')?.innerText.includes('\(CommandLine.arguments[2]) catalog records')", "document.querySelectorAll('nav button')[7].click()"),
            ("custom book choices", "document.querySelectorAll('#picker input').length===\(CommandLine.arguments[2]) && !!document.querySelector('#reader input[name=architecture]') && !!document.querySelector('#reader select[name=policy] option[value=HYBRID]') && !!document.querySelector('#build')", "document.querySelectorAll('nav button')[9].click()"),
            ("workspace book history", "document.querySelectorAll('#books a').length===3 && document.querySelector('#books').innerText.includes('reference-08')", "document.querySelectorAll('nav button')[5].click()"),
            ("workspace figures", "document.querySelector('.fig-window img')?.naturalWidth>0", "void 0")
        ]
        func step(_ i: Int, _ retry: Int) {
            guard i < checks.count else { exit(0) }
            let (name, condition, next) = checks[i]
            browser.evaluateJavaScript(condition) { value, _ in
                if value as? Bool == true {
                    print("Verified",name); fflush(stdout)
                    self.browser.evaluateJavaScript(next)
                    DispatchQueue.main.asyncAfter(deadline: .now()+0.35) { step(i+1, 0) }
                } else if retry > 120 {
                    print("Failed",name); exit(1)
                } else {
                    DispatchQueue.main.asyncAfter(deadline: .now()+0.2) { step(i, retry+1) }
                }
            }
        }
        step(0,0)
    }
}
