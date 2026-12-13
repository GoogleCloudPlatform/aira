import { Header } from "@/components"
import { homeMetadata } from "../setup";

export const metadata = homeMetadata

export default async function Layout({ children } : { children: React.ReactNode }) {
    return (
        <main className='relative h-full w-full flex flex-col md:flex-row bg-background dark:bg-darkBackground text-white overflow-hidden print:block print:h-auto print:overflow-visible print:bg-white print:text-slate-900'>
            <header className="print:hidden">
                <Header />
            </header>
            
            <section className="w-full h-full p-2 overflow-hidden print:h-auto print:overflow-visible print:p-0">
                {children}
            </section>
        </main>
    )
}
